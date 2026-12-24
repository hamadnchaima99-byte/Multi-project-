"""Statistiques de réception (RFC 3550) : pertes, jitter, délai, débit."""
import csv
import os

CLOCK_RATE = 90000


class ReceptionStats:
    def __init__(self):
        self.base_seq = None
        self.max_seq = None          # numéro de séquence étendu (sans retour à 0)
        self.seen = set()
        self.received = 0            # paquets uniques
        self.duplicates = 0
        self.reordered = 0
        self.jitter = 0.0            # en unités d'horloge RTP (90 kHz)
        self.prev_transit = None
        self.delays = []
        self.bytes_interval = 0
        self.rr_expected = 0         # valeurs au dernier RR
        self.rr_received = 0

    def extend_seq(self, seq):
        if self.max_seq is None:
            return seq
        delta = (seq - self.max_seq) & 0xFFFF
        if delta >= 0x8000:
            delta -= 0x10000
        return self.max_seq + delta

    def update(self, seq, timestamp, arrival, size):
        """Retourne le seq étendu, ou None si le paquet est un doublon."""
        ext = self.extend_seq(seq)
        if ext in self.seen:
            self.duplicates += 1
            return None
        self.seen.add(ext)
        if len(self.seen) > 20000:
            self.seen = {s for s in self.seen if s > ext - 10000}

        if self.base_seq is None:
            self.base_seq = self.max_seq = ext
        elif ext > self.max_seq:
            self.max_seq = ext
        else:
            self.reordered += 1
            self.base_seq = min(self.base_seq, ext)
        self.received += 1
        self.bytes_interval += size

        # J = J + (|D| - J) / 16
        transit = arrival * CLOCK_RATE - timestamp
        if self.prev_transit is not None:
            d = abs(transit - self.prev_transit)
            if d < CLOCK_RATE * 10:  # ignore le retour à 0 du timestamp
                self.jitter += (d - self.jitter) / 16
        self.prev_transit = transit
        return ext

    @property
    def expected(self):
        return 0 if self.base_seq is None else self.max_seq - self.base_seq + 1

    @property
    def lost(self):
        return max(0, self.expected - self.received)

    @property
    def jitter_ms(self):
        return self.jitter / CLOCK_RATE * 1000

    def fraction_lost(self):
        """Fraction perdue depuis le dernier RR, sur 8 bits."""
        expected = self.expected - self.rr_expected
        lost = expected - (self.received - self.rr_received)
        self.rr_expected, self.rr_received = self.expected, self.received
        if expected <= 0 or lost <= 0:
            return 0
        return min(255, lost * 256 // expected)


class CsvLogger:
    COLUMNS = ["temps_s", "paquets_recus", "perdus", "perte_pct", "doublons",
               "desordre", "en_retard", "jitter_ms", "delai_ms", "debit_kbps",
               "images_ok", "images_ignorees"]

    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.file = open(path, "w", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(self.COLUMNS)

    def write(self, row):
        self.writer.writerow(row)
        self.file.flush()

    def close(self):
        self.file.close()
