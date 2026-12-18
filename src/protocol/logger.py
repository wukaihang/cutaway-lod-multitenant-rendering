"""流式日志：逐条追加、逐条 flush，读取端按需迭代，不整批驻留内存。"""
import json
import os
from typing import Iterator

from .events import Event, unique_events


class EventLogWriter:
    def __init__(self, path: str):
        self.path = path
        self._seen = ({e.event_id for e in EventLogReader(path)}
                      if os.path.exists(path) else set())
        self._fh = open(path, "a", encoding="utf-8")

    def emit(self, event: Event) -> None:
        if event.event_id in self._seen:
            raise ValueError(f"event_id 重复：{event.event_id}")
        self._fh.write(json.dumps(event.to_dict(), ensure_ascii=False,
                                  sort_keys=True) + "\n")
        self._fh.flush()
        self._seen.add(event.event_id)

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "EventLogWriter":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class EventLogReader:
    def __init__(self, path: str):
        self.path = path

    def __iter__(self) -> Iterator[Event]:
        with open(self.path, "r", encoding="utf-8") as fh:
            yield from unique_events(Event.from_dict(json.loads(line))
                                     for line in fh if line.strip())
