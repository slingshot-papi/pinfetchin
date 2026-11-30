"""
PinFetch Application Entrypoint.
Supports both `python app.py` (local development) and `gunicorn app:app` (production).
"""

import socket
from pinfetch import create_app
from pinfetch.config import Config

app = create_app()


def _print_startup_banner(port: int) -> None:
    wifi_ips = []
    vpn_ips = []
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if ip.startswith("192.168.") and not ip.startswith("192.168.56."):
                wifi_ips.append(ip)
            elif ip.startswith("10."):
                vpn_ips.append(ip)
    except Exception:
        pass

    print("\n=======================================================")
    print(" PinFetch - Pinterest Video & Image Downloader")
    print("=======================================================")
    print(f" [PC / Laptop]:          http://localhost:{port}")
    for ip in wifi_ips:
        print(f" [Phone / Tablet Wi-Fi]: http://{ip}:{port}")
    if vpn_ips:
        print(f"\n ⚠️ VPN Detected ({', '.join(vpn_ips)}):")
        print(" If your phone cannot connect, enable 'Allow LAN' in your")
        print(" VPN app, or temporarily pause the VPN so local devices connect.")
    print("=======================================================\n")


if __name__ == "__main__":
    _print_startup_banner(Config.PORT)
    app.run(host="0.0.0.0", port=Config.PORT, debug=False, threaded=True)
