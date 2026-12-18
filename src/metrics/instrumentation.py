"""耗时事件埋点：只记录时钟源给出的真实时间戳，不生成或填充耗时。"""
from abc import ABC, abstractmethod
from contextlib import contextmanager

from ..protocol.clock import ClockSource
from ..protocol.events import Event, EventFactory, EventKind
from ..protocol.logger import EventLogWriter


class EventSink(ABC):
    @abstractmethod
    def emit(self, event: Event) -> None:
        raise NotImplementedError


class NullSink(EventSink):
    def emit(self, event: Event) -> None:
        pass


class ListSink(EventSink):
    def __init__(self):
        self.events = []

    def emit(self, event: Event) -> None:
        self.events.append(event)


class WriterSink(EventSink):
    """流式落地：逐条写入并 flush。"""
    def __init__(self, writer: EventLogWriter):
        self.writer = writer

    def emit(self, event: Event) -> None:
        self.writer.emit(event)


@contextmanager
def measure(factory: EventFactory, sink: EventSink, clock: ClockSource,
            start_kind: EventKind, end_kind: EventKind,
            request_id=None, session_id=None, input_seq=None, **payload):
    """成对埋点；异常时也记录终点，保证事件守恒。"""
    sink.emit(factory.make(start_kind, clock.now(), request_id=request_id,
                           session_id=session_id, input_seq=input_seq,
                           **payload))
    try:
        yield
    finally:
        sink.emit(factory.make(end_kind, clock.now(), request_id=request_id,
                               session_id=session_id, input_seq=input_seq,
                               **payload))
