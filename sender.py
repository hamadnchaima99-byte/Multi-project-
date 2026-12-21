import random
import cv2 as cv
import numpy as np
import socket
from common.rtp import create_rtp_header
from common.rtcp import NTP_EPOCH_OFFSET,get_ntp_timestamp, create_rtcp_header
import time

CLOCK_RATE = 90000
timestamp = 0
sequence_number =0
ssrc = random.randint(0, 2**32 - 1)
port_RTP = 5004
port_RTCP = 5005
socket_rtp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
socket_rtcp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

receiver_ip = "127.0.0.1"
cap=cv.VideoCapture("videos/limoni.mp4")
FPS = cap.get(cv.CAP_PROP_FPS)
if FPS <= 0:
    raise ValueError("Invalid video FPS")
timestamp_increment = int(CLOCK_RATE / FPS)
frame_duration = 1 / FPS

packet_sent=0
bytes_sent=0


def send_frame(frame):
    global timestamp, sequence_number, ssrc
    global packet_sent, bytes_sent
    timestamp = (timestamp + timestamp_increment) % (2**32)
    success, encoded_image = cv.imencode('.jpg', frame, [cv.IMWRITE_JPEG_QUALITY, 70])
    if not success:
        return

    jpeg_data = encoded_image.tobytes()
   

    for i in range(0, len(jpeg_data), 1400):
        chunk = jpeg_data[i:i+1400]
        marker = 1 if i + 1400 >= len(jpeg_data) else 0
        
        rtp_header = create_rtp_header(sequence_number, timestamp, ssrc, marker)
        sequence_number = (sequence_number + 1) % 65536

        packet = rtp_header + chunk
        sent = socket_rtp.sendto(packet, (receiver_ip, port_RTP))

        packet_sent += 1
        bytes_sent += sent

def send_rtcp_report():
    global ssrc, timestamp, packet_sent, bytes_sent
    ntp_timestamp = get_ntp_timestamp()
    print("NTP timestamp:", ntp_timestamp)
    rtcp_header = create_rtcp_header(ssrc, ntp_timestamp, timestamp, packet_sent, bytes_sent)
    print("RTCP size:", len(rtcp_header))
    socket_rtcp.sendto(rtcp_header, (receiver_ip, port_RTCP))

last_report_time = time.time()  
while True:
    start_time = time.perf_counter()
    ret,frame=cap.read()
    if not ret:
        break
    send_frame(frame)
    if time.time() - last_report_time >= 5:
        send_rtcp_report()
        last_report_time = time.time()
    escape_time = time.perf_counter() - start_time 
    time_to_wait = max(0, frame_duration - escape_time)
    time.sleep(time_to_wait)


cap.release()
socket_rtp.close()
socket_rtcp.close()
print("Total packets sent:", packet_sent)
print("Total bytes sent:", bytes_sent)
print("Total MB sent:", bytes_sent / (1024 * 1024))