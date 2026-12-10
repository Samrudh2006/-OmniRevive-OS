"""
OmniRevive-OS Live Inter-Bank High-Throughput Stream Simulator
=============================================================
Simulates real-world Indian Inter-Bank UPI/Card clearing surges (up to 10,000 tx/sec)
during peak flash sales (Diwali, Big Billion Days, IPL Finals).

Features:
- Chaos Fault Injection (Sudden HDFC/SBI core banking switch timeouts)
- Resilient Kafka/Redpanda style Event Mesh Ingress Buffer with Replay Queue
- Sub-millisecond Backpressure Management
"""

import time
import uuid
import random
import logging
from typing import Dict, List, Any, Optional
from collections import deque

logger = logging.getLogger("OmniRevive.InterBankSimulator")

class ResilientEventMeshBuffer:
    """Ring buffer simulating Kafka-style high-throughput event streaming."""
    def __init__(self, max_capacity: int = 50000):
        self.capacity = max_capacity
        self.buffer = deque(maxlen=max_capacity)
        self.total_ingested = 0
        self.total_recovered = 0
        self.total_dropped = 0

    def push_event(self, event: Dict[str, Any]):
        # A full deque silently discards the oldest entry, so count the eviction
        # instead of reporting a zero-drop buffer that is dropping.
        if self.capacity and len(self.buffer) >= self.capacity:
            self.total_dropped += 1
        self.buffer.append(event)
        self.total_ingested += 1

    def drain_batch(self, batch_size: int = 100) -> List[Dict[str, Any]]:
        batch = []
        for _ in range(min(batch_size, len(self.buffer))):
            batch.append(self.buffer.popleft())
        return batch

class InterBankClearingSimulator:
    """
    High-Throughput Inter-Bank clearing traffic engine.
    """
    def __init__(self):
        self.event_mesh = ResilientEventMeshBuffer()
        self.active_chaos_injections: Dict[str, Dict[str, Any]] = {}

    def inject_chaos_outage(self, bank: str, outage_type: str = "CORE_BANKING_TIMEOUT", duration_sec: float = 60.0):
        """Simulates sudden core switch degradation at an issuing bank."""
        self.active_chaos_injections[bank.upper()] = {
            "outage_type": outage_type,
            "start_time": time.time(),
            "duration_sec": duration_sec,
            "failure_rate_multiplier": 8.5
        }
        logger.warning(f"[CHAOS INJECTION] Injected {outage_type} on bank {bank.upper()} for {duration_sec}s.")

    def clear_chaos(self, bank: Optional[str] = None):
        if bank:
            self.active_chaos_injections.pop(bank.upper(), None)
        else:
            self.active_chaos_injections.clear()

    def generate_surge_stream(self, rate_tps: int = 1000, duration_seconds: float = 1.0) -> Dict[str, Any]:
        """
        Generates high-throughput synthetic stream and routes through the control plane.
        """
        start_time = time.time()
        total_tx = int(rate_tps * duration_seconds)
        banks = ["HDFC", "SBI", "ICICI", "AXIS", "KOTAK", "PNB"]
        
        simulated_events = []
        failovers_triggered = 0

        for i in range(total_tx):
            bank = random.choice(banks)
            amt = round(random.uniform(250.0, 15000.0), 2)
            
            # Check chaos condition
            is_failing = False
            if bank in self.active_chaos_injections:
                inj = self.active_chaos_injections[bank]
                if (time.time() - inj["start_time"]) <= inj["duration_sec"]:
                    is_failing = (random.random() < 0.85)

            if not is_failing:
                is_failing = (random.random() < 0.12)  # 12% baseline drop

            status = "FAILED_DROPPED" if is_failing else "SUCCESS"
            routed_rail = "PHONEPE" if is_failing else "RAZORPAY"

            if is_failing:
                failovers_triggered += 1

            evt = {
                "tx_id": f"tx_stream_{uuid.uuid4().hex[:10]}",
                "timestamp": time.time(),
                "bank": bank,
                "amount": amt,
                "status": status,
                "routed_rail": routed_rail,
                "latency_ms": round(random.uniform(45.0, 180.0) if not is_failing else random.uniform(850.0, 2400.0), 2)
            }
            self.event_mesh.push_event(evt)
            if len(simulated_events) < 10:
                simulated_events.append(evt)

        elapsed = max(0.001, time.time() - start_time)
        # This is how fast this process built synthetic events in memory. It is a
        # real stopwatch reading of the loop below, and nothing more: it is not
        # app throughput, not clearing throughput and not a benchmark. It used to
        # be published as "actual_throughput_tps" next to the target, where a
        # reader would take it for measured payment throughput.
        generation_rate = round(total_tx / elapsed, 1)

        return {
            "is_simulated": True,
            "simulated_tps_target": rate_tps,
            "events_generated": total_tx,
            "generation_elapsed_ms": round(elapsed * 1000.0, 2),
            "generation_rate_events_per_sec": generation_rate,
            "measurement_note": (
                "generation_rate_events_per_sec times how fast this process built the "
                "synthetic events in memory; it is not app, payment-network or clearing throughput"
            ),
            "total_transactions_processed": total_tx,
            "failovers_dynamically_routed": failovers_triggered,
            "event_mesh_buffer_depth": len(self.event_mesh.buffer),
            "event_mesh_evicted": self.event_mesh.total_dropped,
            "active_chaos_nodes": list(self.active_chaos_injections.keys()),
            "sample_stream_records": simulated_events,
            "backpressure_status": "NO_EVENTS_DROPPED" if self.event_mesh.total_dropped == 0 else "EVENTS_EVICTED_FROM_BUFFER"
        }

interbank_simulator = InterBankClearingSimulator()
