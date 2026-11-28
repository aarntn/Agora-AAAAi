"""Time frames from the board.  Usage: python buckl_fps.py http://BOARD_IP"""
import sys, time, urllib.request

base = sys.argv[1].rstrip('/') + '/api/lua/buckl'
for path, count in (('/shot', 40), ('/imu', 40)):
    times = []
    for _ in range(count):
        start = time.perf_counter()
        data = urllib.request.urlopen(base + path, timeout=8).read()
        times.append(time.perf_counter() - start)
    times.sort()
    print(f"{path}: {count / sum(times):.1f}/s  median {times[count // 2] * 1000:.0f} ms  "
          f"worst {times[-1] * 1000:.0f} ms  last size {len(data)} bytes")
    if path == '/shot':
        open('shot.jpg', 'wb').write(data)
        print('saved shot.jpg: open it and check focus')
