"""밖으로 나가는 연결을 공공데이터포털 API(apis.data.go.kr) 한 곳으로 못 박는다.

12/6 Be My Agent Agent 릴리즈 v1.2 검수 반려 사유: 「호스팅된 서버가 외부로 다시 내보낼 수 있습니다. 플랫폼 밖으로 나간
데이터는 저장·재전송 여부를 확인하거나 통제할 수 없어 승인하지 않습니다」. 이 서버가 밖으로 보내는 것은 공공 지번 식별값
(시군구·법정동 코드, 번·지, 동·호 이름)과 공공데이터포털 인증키뿐이고 받는 곳은 국토교통부 건축HUB 하나다. 그 사실을
코드 설명이 아니라 프로세스 수준 장치로 지키려고, 이름 풀기(getaddrinfo)와 연결(connect)을 감싸 허용 목록 밖이면 막는다.
"""
from __future__ import annotations

import ipaddress
import socket
import threading

ALLOWED_HOSTS = frozenset({"apis.data.go.kr"})
LOCAL_HOSTS = frozenset({None, "", "0.0.0.0", "::", "127.0.0.1", "::1", "localhost"})


class EgressBlocked(OSError):
    """허용 목록 밖으로 나가려는 연결."""


_lock = threading.Lock()
_allowed_ips: set[str] = set()
_installed = False
_orig_getaddrinfo = socket.getaddrinfo
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex


def _host(h):
    if isinstance(h, bytes):
        h = h.decode("idna")
    return h.lower().rstrip(".") if isinstance(h, str) else h


def _is_local_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return a.is_loopback or a.is_unspecified


def check_url_host(host) -> None:
    """요청 주소의 호스트가 허용 목록인지 본다(연결 전에 한 번 더)."""
    if _host(host) not in ALLOWED_HOSTS:
        raise EgressBlocked(f"허용 목록 밖 주소로는 연결하지 않습니다: {host}")


def _guarded_getaddrinfo(host, *args, **kwargs):
    h = _host(host)
    if h in LOCAL_HOSTS or (isinstance(h, str) and _is_local_ip(h)):
        return _orig_getaddrinfo(host, *args, **kwargs)
    if h not in ALLOWED_HOSTS:
        raise EgressBlocked(f"허용 목록 밖 주소로는 연결하지 않습니다: {host}")
    res = _orig_getaddrinfo(host, *args, **kwargs)
    with _lock:
        _allowed_ips.update(r[4][0] for r in res)
    return res


def _check_addr(sock, address):
    if sock.family not in (socket.AF_INET, socket.AF_INET6):
        return
    ip = address[0] if isinstance(address, tuple) else str(address)
    if _is_local_ip(ip):
        return
    with _lock:
        ok = ip in _allowed_ips
    if not ok:
        raise EgressBlocked(f"허용 목록에서 풀린 주소가 아니라 연결하지 않습니다: {ip}")


def _guarded_connect(self, address):
    _check_addr(self, address)
    return _orig_connect(self, address)


def _guarded_connect_ex(self, address):
    _check_addr(self, address)
    return _orig_connect_ex(self, address)


def install() -> None:
    """프로세스 전체에 한 번 건다. 서버 시작 때 부른다."""
    global _installed
    if _installed:
        return
    socket.getaddrinfo = _guarded_getaddrinfo
    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex
    _installed = True


def uninstall() -> None:
    """테스트용."""
    global _installed
    socket.getaddrinfo = _orig_getaddrinfo
    socket.socket.connect = _orig_connect
    socket.socket.connect_ex = _orig_connect_ex
    with _lock:
        _allowed_ips.clear()
    _installed = False
