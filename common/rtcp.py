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