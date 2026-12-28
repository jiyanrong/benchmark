
import gzip
import struct
from pathlib import Path

src = Path("datasets/raw/MAWI.gz")
dst = Path("datasets/converted/MAWI.dat")
dst.parent.mkdir(parents=True, exist_ok=True)

total_packets = 0
ipv4_packets = 0
skipped = 0

with gzip.open(src, "rb") as fin, dst.open("wb") as fout:
    header = fin.read(24)

    if len(header) != 24 or header[:4] != bytes.fromhex("d4c3b2a1"):
        raise ValueError("不是预期的小端 PCAP 文件")

    linktype = struct.unpack("<I", header[20:24])[0]
    if linktype != 1:
        raise ValueError(f"暂不支持的 LinkType: {linktype}")

    while True:
        pkt_header = fin.read(16)

        if not pkt_header:
            break

        if len(pkt_header) != 16:
            raise ValueError("PCAP 数据包头部不完整")

        _, _, incl_len, _ = struct.unpack("<IIII", pkt_header)
        packet = fin.read(incl_len)

        if len(packet) != incl_len:
            raise ValueError("PCAP 数据包内容不完整")

        total_packets += 1

        if len(packet) < 34:
            skipped += 1
            continue

        offset = 12
        eth_type = int.from_bytes(packet[offset:offset + 2], "big")
        ip_start = 14

        # 处理常见 VLAN 标签
        while eth_type in (0x8100, 0x88A8, 0x9100):
            if len(packet) < ip_start + 4:
                break
            eth_type = int.from_bytes(
                packet[ip_start + 2:ip_start + 4], "big"
            )
            ip_start += 4

        if eth_type != 0x0800:
            skipped += 1
            continue

        if len(packet) < ip_start + 20:
            skipped += 1
            continue

        if packet[ip_start] >> 4 != 4:
            skipped += 1
            continue

        # IPv4 源地址在 IP 头部偏移 12~15 字节
        src_ip = packet[ip_start + 12:ip_start + 16]

        # 与之前的统一格式一致：4字节ID + 9字节填充
        fout.write(src_ip + bytes(9))
        ipv4_packets += 1

print("转换完成")
print("PCAP总数据包:", total_packets)
print("IPv4有效记录:", ipv4_packets)
print("跳过记录:", skipped)
print("输出文件:", dst)
print("输出大小:", dst.stat().st_size, "bytes")

