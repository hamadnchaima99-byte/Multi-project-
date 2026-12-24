import struct
import time
NTP_EPOCH_OFFSET = 2208988800

def get_ntp_timestamp():
    current_time = time.time()

    seconds = int(current_time) + NTP_EPOCH_OFFSET

    fraction = int((current_time - int(current_time)) * (2**32))

    return (seconds << 32) | fraction

def create_rtcp_header(ssrc,ntp_timestamp,rtp_timestamp,packet_count,bytes_count):
    first_byte=0b10000000
    second_byte=200
    length=6
    return struct.pack("!BBHIQIII",
                       first_byte,
                          second_byte,
                            length,
                            ssrc,
                            ntp_timestamp,
                            rtp_timestamp,
                            packet_count,
                            bytes_count)

# ---------- Ajouts côté récepteur (Personne 2) ----------

def parse_sender_report(data):
    """Retourne les champs d'un SR, ou None si ce n'en est pas un."""
    if len(data) < 28 or data[0] >> 6 != 2 or data[1] != 200:
        return None
    _, _, _, ssrc, ntp, rtp_ts, packets, octets = struct.unpack("!BBHIQIII", data[:28])
    return {"ssrc": ssrc, "ntp": ntp, "rtp_timestamp": rtp_ts,
            "packet_count": packets, "bytes_count": octets}


def create_receiver_report(ssrc, source_ssrc, fraction_lost, cumulative_lost,
                           highest_seq, jitter, lsr, dlsr):
    """RR (PT=201) avec un bloc de rapport : 32 octets."""
    cumulative = max(0, min(cumulative_lost, 0x7FFFFF))
    loss_word = ((fraction_lost & 0xFF) << 24) | cumulative
    return struct.pack("!BBH7I", 0x81, 201, 7, ssrc, source_ssrc, loss_word,
                       highest_seq & 0xFFFFFFFF, int(jitter) & 0xFFFFFFFF, lsr, dlsr)


def parse_receiver_report(data):
    if len(data) < 32 or data[0] >> 6 != 2 or data[1] != 201:
        return None
    _, _, _, ssrc, source, loss, highest, jitter, lsr, dlsr = struct.unpack("!BBH7I", data[:32])
    return {"ssrc": ssrc, "source_ssrc": source, "fraction_lost": loss >> 24,
            "cumulative_lost": loss & 0xFFFFFF, "highest_seq": highest,
            "jitter": jitter, "lsr": lsr, "dlsr": dlsr}


def compute_rtt(report):
    """À appeler chez l'ÉMETTEUR dès la réception d'un RR. RTT en secondes."""
    if report["lsr"] == 0:
        return None
    now = (get_ntp_timestamp() >> 16) & 0xFFFFFFFF
    return ((now - report["lsr"] - report["dlsr"]) & 0xFFFFFFFF) / 65536
