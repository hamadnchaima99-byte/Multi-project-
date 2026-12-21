import struct


def create_rtp_header(sequence_number, timestamp, ssrc, marker):
    first_byte = 0b10000000
    payload_type = 96
    second_byte = (int(bool(marker)) << 7) | payload_type

    return struct.pack(
        "!BBHII",
        first_byte,
        second_byte,
        sequence_number,
        timestamp,
        ssrc,
    )
def paste_rtp_header(header_bytes):
    first_byte, second_byte, sequence_number, timestamp, ssrc = struct.unpack(
        "!BBHII", header_bytes
    )
    marker = (second_byte >> 7) & 0x01
    payload_type = second_byte & 0x7F

    return {
        "first_byte": first_byte,
        "marker": marker,
        "payload_type": payload_type,
        "sequence_number": sequence_number,
        "timestamp": timestamp,
        "ssrc": ssrc,
    }