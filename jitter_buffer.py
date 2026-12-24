"""Jitter buffer : remet les paquets dans l'ordre et lisse les arrivées.

Heure de lecture = base + temps RTP + délai du buffer.
Un paquet manquant est attendu jusqu'à l'heure de lecture du suivant,
ensuite on le considère perdu.
"""
import heapq
from collections import deque

CLOCK_RATE = 90000


class JitterBuffer:
    def __init__(self, delay_ms=100):
        self.delay = delay_ms / 1000
        self.heap = []               # (seq étendu, heure de lecture, paquet)
        self.offsets = deque()       # minimum glissant de (arrivée - temps RTP)
        self.first_ts = None
        self.last_released = None
        self.late = 0

    def push(self, seq, timestamp, arrival, packet):
        if self.last_released is not None and seq <= self.last_released:
            self.late += 1           # arrivé trop tard
            return
        if self.first_ts is None:
            self.first_ts = timestamp
        diff = (timestamp - self.first_ts) & 0xFFFFFFFF
        if diff >= 0x80000000:
            diff -= 0x100000000
        media_time = diff / CLOCK_RATE

        # fenêtre de 2 s : suit un émetteur un peu plus lent que prévu
        offset = arrival - media_time
        while self.offsets and self.offsets[-1][1] >= offset:
            self.offsets.pop()
        self.offsets.append((arrival, offset))
        while self.offsets[0][0] < arrival - 2:
            self.offsets.popleft()

        playout = self.offsets[0][1] + media_time + self.delay
        heapq.heappush(self.heap, (seq, playout, packet))

    def pop_ready(self, now):
        while self.heap and self.heap[0][1] <= now:
            seq, _, packet = heapq.heappop(self.heap)
            self.last_released = seq
            yield seq, packet
