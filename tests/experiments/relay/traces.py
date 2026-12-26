"""Explicit local SDK, no global instrumentation, network exporter or free-text fields."""

from contextlib import contextmanager
from threading import Event

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

from .delivery import CONSUMERS


class Sink(SpanExporter):
    def __init__(self, down):
        self.seen = []
        self.down = down
        self.started = Event()
        self.release = Event()
        self.timed_out = False

    def export(self, spans):
        self.started.set()
        if self.down and not self.release.wait(20):
            self.timed_out = True
        self.seen.extend(spans)
        return SpanExportResult.FAILURE if self.down else SpanExportResult.SUCCESS


@contextmanager
def traced(probe, down):
    sink = Sink(down)
    provider = TracerProvider(
        resource=Resource({"service.name": "relay-test"}), shutdown_on_exit=False
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            sink,
            max_queue_size=4 if down else 128,
            max_export_batch_size=1 if down else 8,
            schedule_delay_millis=20,
        )
    )
    tracer = provider.get_tracer("relay")

    def span(name):
        return tracer.start_as_current_span(
            "relay.apply",
            attributes={"consumer": name},
            record_exception=False,
            set_status_on_exception=False,
        )

    probe.span = span
    try:
        if down:
            for _ in range(16):
                with span("ledger"):
                    pass
            assert sink.started.wait(2)
            from .order_probe import check

            with tracer.start_as_current_span(
                "relay.order", record_exception=False, set_status_on_exception=False
            ):
                check()
            assert not sink.release.is_set() and not sink.timed_out
        yield
    finally:
        sink.release.set()
        provider.shutdown()
    assert not sink.timed_out
    for item in sink.seen:
        assert not item.events
        if item.name == "relay.order":
            assert down and not item.attributes
            continue
        assert item.name == "relay.apply"
        assert set(item.attributes) == {"consumer"} and item.attributes["consumer"] in CONSUMERS
    if down:
        assert 0 < len(sink.seen) <= 5
    else:
        assert len(sink.seen) == 2 * (len(probe.events) + 1)
    print("CHECK", probe.trial, "local_spans", len(sink.seen), "outage", down)
