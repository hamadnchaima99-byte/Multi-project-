"""Récepteur vidéo RTP/MJPEG + rapports RTCP (Machine B)."""
import argparse
import queue
import random
import select
import socket
import threading
import time

import cv2 as cv
import numpy as np

from common.rtp import paste_rtp_header
from common.rtcp import (get_ntp_timestamp, parse_sender_report,
                         create_receiver_report)
from jitter_buffer import JitterBuffer
from stats import ReceptionStats, CsvLogger, CLOCK_RATE


class FrameAssembler:
    """Regroupe les paquets d'une image (même timestamp, marker sur le dernier)."""

    def __init__(self):
        self.timestamp = None
        self.chunks = []
        self.last_seq = None
        self.broken = False
        self.ok = 0
        self.dropped = 0

    def add(self, seq, header, payload):
        jpeg = None
        if header["timestamp"] != self.timestamp:
            if self.chunks:          # image précédente sans marker
                self.dropped += 1
            self.timestamp = header["timestamp"]
            self.chunks, self.broken = [], False
        elif seq != self.last_seq + 1:
            self.broken = True       # trou au milieu de l'image
        self.chunks.append(payload)
        self.last_seq = seq

        if header["marker"]:
            data = b"".join(self.chunks)
            # FFD8/FFD9 : début et fin JPEG (détecte le 1er paquet perdu)
            if not self.broken and data[:2] == b"\xff\xd8" and data[-2:] == b"\xff\xd9":
                jpeg = data
                self.ok += 1
            else:
                self.dropped += 1
            self.chunks = []
        return jpeg


def receive_rtp(sock, packets):
    """Thread : date chaque paquet dès son arrivée."""
    while True:
        try:
            data, _ = sock.recvfrom(2048)
        except socket.timeout:
            continue
        except OSError:
            return
        packets.put((time.time(), data))


def main():
    parser = argparse.ArgumentParser(description="Récepteur RTP/RTCP")
    parser.add_argument("--rtp-port", type=int, default=5004)
    parser.add_argument("--rtcp-port", type=int, default=5005)
    parser.add_argument("--buffer", type=int, default=100, help="jitter buffer en ms")
    parser.add_argument("--csv", default="results/stats.csv")
    parser.add_argument("--no-display", action="store_true")
    parser.add_argument("--duration", type=float, default=0, help="arrêt après N secondes")
    args = parser.parse_args()

    rtp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rtp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
    rtp_sock.bind(("0.0.0.0", args.rtp_port))
    rtp_sock.settimeout(0.5)
    rtcp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rtcp_sock.bind(("0.0.0.0", args.rtcp_port))

    packets = queue.Queue()
    threading.Thread(target=receive_rtp, args=(rtp_sock, packets), daemon=True).start()

    my_ssrc = random.getrandbits(32)
    stats, jbuf, frames = ReceptionStats(), JitterBuffer(args.buffer), FrameAssembler()
    log = CsvLogger(args.csv)
    source_ssrc = None
    sr, sr_arrival, sender_addr = None, 0, None

    start = last_log = last_rr = time.time()
    print(f"En attente sur les ports {args.rtp_port}/{args.rtcp_port} (q pour quitter)")

    try:
        while not args.duration or time.time() - start < args.duration:
            # 1. paquets RTP -> statistiques + jitter buffer
            try:
                item = packets.get(timeout=0.005)
                while True:
                    arrival, data = item
                    if len(data) > 12:
                        header = paste_rtp_header(data[:12])
                        if header["first_byte"] >> 6 == 2 and header["payload_type"] == 96:
                            if header["ssrc"] != source_ssrc:  # nouvel émetteur
                                source_ssrc = header["ssrc"]
                                stats = ReceptionStats()
                                jbuf = JitterBuffer(args.buffer)
                                frames = FrameAssembler()
                            seq = stats.update(header["sequence_number"],
                                               header["timestamp"], arrival, len(data))
                            if seq is not None:
                                jbuf.push(seq, header["timestamp"], arrival,
                                          (header, data[12:]))
                            # délai : correspondance NTP <-> RTP donnée par le SR
                            if sr and sr["ssrc"] == source_ssrc:
                                diff = (header["timestamp"] - sr["rtp_timestamp"]) & 0xFFFFFFFF
                                if diff >= 0x80000000:
                                    diff -= 0x100000000
                                sent = sr["ntp"] / 2**32 - 2208988800 + diff / CLOCK_RATE
                                stats.delays.append((arrival - sent) * 1000)
                    item = packets.get_nowait()
            except queue.Empty:
                pass

            # 2. Sender Report
            while select.select([rtcp_sock], [], [], 0)[0]:
                try:
                    data, addr = rtcp_sock.recvfrom(1500)
                except ConnectionError:      # Windows : émetteur arrêté
                    break
                report = parse_sender_report(data)
                if report:
                    sr, sr_arrival, sender_addr = report, time.time(), addr

            # 3. reconstruction et affichage
            for seq, (header, payload) in jbuf.pop_ready(time.time()):
                jpeg = frames.add(seq, header, payload)
                if jpeg and not args.no_display:
                    image = cv.imdecode(np.frombuffer(jpeg, np.uint8), cv.IMREAD_COLOR)
                    if image is not None:
                        cv.imshow("Recepteur RTP", image)
            if not args.no_display and cv.waitKey(1) & 0xFF == ord("q"):
                break

            now = time.time()
            # 4. Receiver Report toutes les 5 s, vers la source du SR
            if now - last_rr >= 5 and sender_addr and source_ssrc is not None:
                lsr = (sr["ntp"] >> 16) & 0xFFFFFFFF
                dlsr = int((now - sr_arrival) * 65536)
                rr = create_receiver_report(
                    my_ssrc, source_ssrc, stats.fraction_lost(), stats.lost,
                    stats.max_seq, stats.jitter, lsr, dlsr)
                rtcp_sock.sendto(rr, sender_addr)
                last_rr = now

            # 5. une ligne de statistiques par seconde
            if now - last_log >= 1 and source_ssrc is not None:
                loss = 100 * stats.lost / stats.expected if stats.expected else 0
                delay = sum(stats.delays) / len(stats.delays) if stats.delays else None
                rate = stats.bytes_interval * 8 / (now - last_log) / 1000
                log.write([round(now - start, 1), stats.received, stats.lost,
                           round(loss, 2), stats.duplicates, stats.reordered,
                           jbuf.late, round(stats.jitter_ms, 3),
                           "" if delay is None else round(delay, 2), round(rate),
                           frames.ok, frames.dropped])
                print(f"perte {loss:5.2f}% | jitter {stats.jitter_ms:6.2f} ms | "
                      f"délai {'-' if delay is None else f'{delay:.1f} ms'} | "
                      f"{rate:7.0f} kbit/s | images {frames.ok} ok, {frames.dropped} ignorées")
                stats.bytes_interval, stats.delays, last_log = 0, [], now
    except KeyboardInterrupt:
        pass
    finally:
        rtp_sock.close()
        rtcp_sock.close()
        log.close()
        cv.destroyAllWindows()


if __name__ == "__main__":
    main()
