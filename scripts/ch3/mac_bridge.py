"""S0 单会话 HTTP 回环桥。服务由调用者注入，命令行仅供 CPU 合成诊断。"""
import argparse
import hashlib
import json
import math
import socket
import struct
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from src.client import VOLUME_FRAGMENT_GLSL, VOLUME_VERTEX_GLSL
from src.collaboration.baselines import StrategyContext, build_strategy
from src.collaboration.delivery import DeliveryLedger, build_render_request, classify_terminal
from src.collaboration.session import FeedbackSession
from src.protocol import (
    ClockDomain, Endpoint, EventFactory, EventKind, FeedbackRecord, HostClockSource,
    QualityState, RequestVersion, SceneState, Timestamp, clock_difference,
)
from src.render import Camera, SyntheticRaycastBackend, VolumeAccessor, render_to_png

CLIENT = Path(__file__).resolve().parents[2] / "src" / "client"


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class BrowserInput:
    version: RequestVersion
    scene: SceneState
    minimum: QualityState
    target: QualityState
    phase: str = "active"
    strategy: str = "B3-0"
    deadline_s: float = None
    stable_s: float = None
    view: dict = None
    transfer: list = None
    fault: str = None


@dataclass(frozen=True)
class ProxyVolume:
    data: bytes
    shape_zyx: tuple
    quality: QualityState

    def __post_init__(self):
        if (len(self.shape_zyx) != 3 or min(self.shape_zyx) <= 0 or
                len(self.data) != 4 * math.prod(self.shape_zyx) or
                self.quality.is_fine or self.quality.proxy_level not in ("P1", "P2", "P3")):
            raise ValueError("代理需要固定档、ZYX 和小端 float32")


class Bridge:
    def __init__(self, inputs, render, sink, on_terminal, on_raw, proxy, host):
        self.items = list(inputs)
        self.render, self.sink, self.terminal, self.raw = render, sink, on_terminal, on_raw
        self.clock = HostClockSource(socket.gethostname(), Endpoint.SERVER)
        self.factory = EventFactory("http")
        self.ledger = DeliveryLedger()
        self.session = FeedbackSession(self.items[0].version.session_id, sink)
        self.host = host
        self.proxy = proxy
        self.proxy_hash = digest(proxy.data) if proxy else None
        self.index = 0
        self.pending = None
        self.origin = None
        self.done = False
        self.plan = [self._plan(i, x) for i, x in enumerate(self.items)]

    def _plan(self, i, item):
        if (item.strategy not in ("B3-0", "B3-2") or
                item.phase not in ("active", "decel", "static") or
                item.version.session_id != self.session.session_id or
                (i and self.items[i-1].version.input_seq >= item.version.input_seq) or
                not item.target.is_fine or item.target.encode_tier != "PNG"):
            raise ValueError("S0 需要单会话、递增输入、B3-0/2 与精帧 PNG")
        if item.fault not in (None, "wrong_scene", "stale", "missing", "proxy_only"):
            raise ValueError("未知故障")
        if item.fault == "stale" and i + 1 == len(self.items):
            raise ValueError("过期注入需后续输入")
        if item.fault == "proxy_only" and item.strategy != "B3-2":
            raise ValueError("仅代理需 B3-2")
        for value in (item.deadline_s, item.stable_s):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("窗口与截止期必须为有限正秒数")
        use_proxy = item.strategy == "B3-2"
        if use_proxy and (not self.proxy or not item.view or not item.transfer or
                          not math.isclose(item.view.get("step", 0) * max(item.view.get("extent", [1])),
                                           self.proxy.quality.sample_step)):
            raise ValueError("B3-2 需要已绑定的代理、传递函数和 view.step")
        level = self.proxy.quality.proxy_level if use_proxy else "P0"
        ctx = StrategyContext("target", dict(proxy_level=level, cloud_tier="target",
                                             fine_delivery="ON_INPUT"))
        action = build_strategy(item.strategy, {}).decide(None, ctx)
        return dict(index=i, version=item.version.to_dict(),
                    request_id=f"{item.version.session_id}-r{item.version.input_seq}",
                    scene_hash=digest(item.scene.signature().encode()),
                    action=action.to_dict(), strategy=item.strategy,
                    target=item.target.to_dict(), view=item.view, transfer=item.transfer,
                    phase=item.phase, stable_s=item.stable_s, fault=item.fault)

    def config(self):
        proxy = None
        if self.proxy and any(x.strategy == "B3-2" for x in self.items):
            proxy = dict(quality=self.proxy.quality.to_dict(), shape=self.proxy.shape_zyx,
                         sha256=self.proxy_hash, vertexSource=VOLUME_VERTEX_GLSL,
                         fragmentSource=VOLUME_FRAGMENT_GLSL)
        return dict(inputs=self.plan, proxy=proxy)

    def stamp(self, ms):
        if type(ms) not in (int, float) or ms < 0:
            raise ValueError("缺少浏览器毫秒读数")
        return Timestamp(ms / 1000, ClockDomain.BROWSER_PROXY, Endpoint.CLIENT,
                         self.host, "performance.now()，软件呈现代理")

    def emit(self, request, kind, at, **payload):
        self.sink.emit(self.factory.make(kind, at, request.request_id, request.session_id,
                                         request.input_seq, version=request.version.to_dict(),
                                         **payload))

    def _input(self, i, ms):
        x = self.items[i]
        self.session.input(x.version, self.stamp(ms), phase=x.phase, fault=x.fault,
                           strategy=x.strategy, scene_signature=x.scene.signature(),
                           action=self.plan[i]["action"], input_ms=ms)

    def _work(self, request):
        self.emit(request, EventKind.SERVER_QUEUE_EXIT, self.clock.now())
        return self.render(request, self.clock, self.sink)

    def begin(self, msg, arrival, worker):
        if self.pending is not None or msg["index"] != self.index:
            raise ValueError("输入重复或未按顺序到达")
        i = self.index
        x, plan = self.items[i], self.plan[i]
        start = self.stamp(msg["input_ms"])
        if self.session.version != x.version:
            self._input(i, msg["input_ms"])
        elif self.session.start != start:
            raise ValueError("过期用例的后续输入时间不一致")
        deadline = replace(start, value=start.value+x.deadline_s) if x.deadline_s else None
        request = build_render_request(
            plan["request_id"], x.version.session_id, x.version.input_seq, "s0",
            x.scene, x.version, x.minimum, x.target, x.phase, start, deadline,
            arrival=arrival, service_hint=dict(fault=x.fault, strategy=x.strategy))
        if x.strategy == "B3-2":
            ts = self.stamp(msg["proxy_ms"])
            if msg["proxy_sha256"] != self.proxy_hash or not clock_difference(start, ts)[0]:
                raise ValueError("代理数据或时钟不匹配")
            fb = FeedbackRecord(request.request_id, x.scene, x.version, self.proxy.quality,
                                self.proxy_hash, ts, is_proxy=True, detail={"hash_scope": "volume"})
            d = self.session.present(request, fb, ts)
            self.raw(dict(index=i, proxy_decision=d.to_dict(), proxy_hash_scope="volume"))
        if x.fault == "proxy_only":
            self.index += 1
            return 204, {}, b""
        sent = self.stamp(msg["sent_ms"])
        if not clock_difference(start, sent)[0]:
            raise ValueError("上行早于输入")
        self.emit(request, EventKind.UPLINK_SENT, sent, sent_ms=msg["sent_ms"])
        self.emit(request, EventKind.SERVER_ARRIVAL, arrival, fault=x.fault)
        self.ledger.arrival(request.request_id)
        try:
            out = worker.submit(self._work, request).result()
            if (out.scene_signature != x.scene.signature() or out.version_key != x.version.key()
                    or out.quality != x.target or out.sha256 != digest(out.png_bytes)
                    or (out.width, out.height) != (x.target.width, x.target.height)):
                raise ValueError("后端输出与请求不匹配")
        except Exception as exc:
            self.finish(request, False, self.clock.now(), "backend_error:" + str(exc))
            raise
        fb = FeedbackRecord(request.request_id, x.scene, x.version, out.quality, out.sha256,
                            out.produced_at, explicit_refinement=True)
        if x.fault == "wrong_scene":
            fb.scene_state = replace(x.scene, field=x.scene.field+"-fault")
        if x.fault == "missing":
            self.finish(request, False, self.clock.now(), "injected_missing")
            return 204, {}, b""
        self.pending = (request, fb, len(out.png_bytes))
        decision = self.session.check(request, fb)
        meta = dict(request_id=request.request_id, version=fb.version.to_dict(),
                    scene_hash=digest(fb.scene_signature.encode()), quality=fb.quality.to_dict(),
                    payload_sha256=out.sha256, decision=decision.to_dict())
        self.raw(dict(index=i, response=meta))
        return 200, {"X-Frame": json.dumps(meta, ensure_ascii=True)}, out.png_bytes

    def finish(self, request, accepted, at, reason):
        record = classify_terminal(request, accepted, accepted, at, reason)
        self.ledger.terminal(record)
        self.terminal(record)
        self.pending = None
        self.index += 1

    def ack(self, msg):
        if not self.pending or msg["index"] != self.index:
            raise ValueError("重复或乱序回执")
        request, fb, size = self.pending
        x = self.items[self.index]
        if x.fault == "stale":
            self._input(self.index + 1, msg["next_input_ms"])
        decision = self.session.check(request, fb)
        self.raw(dict(index=self.index, replacement=decision.to_dict()))
        at = self.stamp(msg["sent_ms"])
        ok = (msg.get("sha256") == fb.payload_sha256 and msg.get("bytes") == size
              and msg.get("width") == fb.quality.width and msg.get("height") == fb.quality.height)
        stages = (("recv_ms", EventKind.DOWNLINK_RECV),
                  ("decoded_ms", EventKind.CLIENT_DECODE_DONE),
                  ("validated_ms", EventKind.CLIENT_VALIDATED),
                  ("composed_ms", EventKind.CLIENT_COMPOSED))
        for key, kind in stages:
            if key not in msg:
                break
            t = self.stamp(msg[key])
            if not clock_difference(at, t)[0]:
                raise ValueError("浏览器阶段时间倒退")
            at = t
            payload = dict(raw_ms=msg[key], payload_sha256=msg.get("sha256"))
            if key == "recv_ms":
                payload.update(byte_count=msg["bytes"])
            if key == "validated_ms":
                payload.update(accepted=ok and decision.accepted, reason=msg.get("error"))
            self.emit(request, kind, at, **payload)
        if "presented_ms" not in msg:
            self.finish(request, False, at, msg.get("error") or decision.reason)
            return
        ts = self.stamp(msg["presented_ms"])
        if (not ok or not decision.accepted or not clock_difference(at, ts)[0]
                or any(k not in msg for k, _ in stages) or msg.get("error")):
            raise ValueError("不合法的呈现证据")
        self.session.present(request, fb, ts)
        if "stable_ms" in msg:
            self.session.observe_stable(request, self.stamp(msg["stable_ms"]), x.stable_s)
        self.finish(request, True, ts, decision.reason)


def serve(inputs, render, sink, on_terminal, on_raw, *, proxy=None, port=8765, host="mac",
          timeout_s=300, on_ready=None):
    """阻塞到 /done。只监听回环地址，单浏览器、顺序诊断，超时/中断保留未闭合记录。"""
    bridge = Bridge(inputs, render, sink, on_terminal, on_raw, proxy, host)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body=b"", content_type="application/json", status=200, headers=None):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/config":
                self.reply(json.dumps(bridge.config(), allow_nan=False).encode())
            elif self.path == "/proxy" and bridge.config()["proxy"]:
                self.reply(proxy.data, "application/octet-stream")
            elif self.path in ("/", "/mac.js", "/volume_preview.js"):
                name = "mac.html" if self.path == "/" else self.path[1:]
                self.reply((CLIENT / name).read_bytes(),
                           "text/html;charset=utf-8" if name.endswith("html") else "text/javascript")
            else:
                self.send_error(404)

        def do_POST(self):
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 1024**2 or self.headers.get_content_type() != "application/json":
                    raise ValueError("消息格式或大小错误")
                body = self.rfile.read(size)
                arrival = bridge.clock.now()
                msg = json.loads(body)
                bridge.raw(dict(path=self.path, message=msg, body_bytes=size, arrival=arrival.to_dict()))
                if bridge.origin is None:
                    bridge.origin = msg["time_origin"]
                if not bridge.origin or msg["time_origin"] != bridge.origin:
                    raise ValueError("页面时钟原点改变")
                if self.path == "/render":
                    status, headers, data = bridge.begin(msg, arrival, worker)
                    self.reply(data, "image/png", status, headers)
                    return
                if self.path == "/ack":
                    bridge.ack(msg)
                elif self.path == "/done":
                    if bridge.index != len(bridge.items) or bridge.pending:
                        raise ValueError("仍有诊断输入或回执待处理")
                    bridge.done = True
                elif self.path == "/error":
                    raise ValueError(msg["error"])
                elif self.path != "/init":
                    raise ValueError("未支持的路径")
                self.reply(status=204)
            except Exception as exc:
                bridge.error = exc
                self.send_error(400, "diagnostic stopped")

    with ThreadPoolExecutor(max_workers=1) as worker, HTTPServer(("127.0.0.1", port), Handler) as server:
        server.timeout = timeout_s
        server.handle_timeout = lambda: setattr(bridge, "error", TimeoutError("等待 Mac 消息超时"))
        bridge.error = None
        if on_ready:
            on_ready(server.server_port)
        while not bridge.done:
            server.handle_request()
            if bridge.error:
                raise bridge.error
    return bridge.ledger.settle()


def demo():
    """小型 CPU 合成夹具，永远不参与真机采集。"""
    vol = [[[float((z + y + x) % 5) / 4 for x in range(6)]
            for y in range(5)] for z in range(4)]
    accessor = VolumeAccessor(vol, (1., 1., 1.), asset_id="synthetic", field_name="f")
    camera = Camera(eye=(2.5, 2., -6.), target=(2.5, 2., 1.5))
    scene = SceneState("synthetic", "f", vars(camera), None, "demo", "L0")
    minimum = QualityState("P0", 8, 8, 1, "none")
    target = QualityState("P0", 8, 8, 0.5, "PNG", True)
    preview = ProxyVolume(struct.pack("<120f", *(x for plane in vol for row in plane for x in row)),
                          (4, 5, 6), replace(minimum, proxy_level="P1"))
    inputs = []
    for i, fault in enumerate([None, "stale", "wrong_scene", "missing", "proxy_only", None]):
        inputs.append(BrowserInput(
            RequestVersion("synthetic", i), scene, minimum, target, phase="static",
            strategy="B3-2" if i >= 4 else "B3-0", deadline_s=2, stable_s=0.01,
            view=dict(cameraObj=[0, 0, -2.5], extent=[5, 4, 3], step=0.2, fov=math.pi/4),
            transfer=[dict(t=0, rgba=[0, 0, 0, 0]), dict(t=1, rgba=[1, 1, 1, 1])],
            fault=fault))

    def render(request, clock, sink):
        return render_to_png(SyntheticRaycastBackend(), accessor, camera,
                             request.target_quality, request, clock, sink)
    return inputs, render, preview


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", required=True, action="store_true", help="仅合成诊断")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    items, render, preview = demo()

    class Console:
        def emit(self, event):
            print(json.dumps(event.to_dict()), flush=True)

    sink = Console()
    print(serve(items, render, sink, sink.emit, lambda m: print(json.dumps(m), flush=True),
                proxy=preview, port=args.port,
                on_ready=lambda p: print(f"synthetic http://127.0.0.1:{p}/", flush=True)).to_dict())
