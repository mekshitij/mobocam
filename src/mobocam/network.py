"""Read local adapter addresses without PowerShell, WMI, DNS services or shell commands."""

import ctypes
import ipaddress
import socket
import sys

IF_ETHERNET = 6
IF_WIFI = 71
OPER_UP = 1
ADDRESS_PREFERRED = 4
BUFFER_SIZE = 15 * 1024
BUFFER_RETRIES = 3
BUFFER_OVERFLOW = 111
NO_DATA = 232
SKIP_UNUSED_ADDRESSES = 2 | 4 | 8
SYSTEM32_DLL_SEARCH = 0x00000800
USB_NETWORK_NAMES = ("apple", "iphone", "android", "rndis", "remote ndis", "usbncm", "usb ncm", "usb tether")
VIRTUAL_NAMES = (
    "virtual",
    "hyper-v",
    "vethernet",
    "wsl",
    "loopback",
    "bluetooth",
    "vpn",
    "pangp",
    "tap-",
    "tunnel",
    "teredo",
    "wireguard",
    "tailscale",
    "zerotier",
)


class _SocketAddress(ctypes.Structure):
    """Represent the Windows SOCKET_ADDRESS ABI prefix."""

    _fields_ = [("pointer", ctypes.c_void_p), ("length", ctypes.c_int)]


class _IPv4(ctypes.Structure):
    """Represent a Windows sockaddr_in without interpreting network-endian ports."""

    _fields_ = [
        ("family", ctypes.c_ushort),
        ("port", ctypes.c_ushort),
        ("address", ctypes.c_ubyte * 4),
        ("padding", ctypes.c_ubyte * 8),
    ]


class _Unicast(ctypes.Structure):
    """Represent the stable IP_ADAPTER_UNICAST_ADDRESS prefix through DadState."""


_Unicast._fields_ = [
    ("length", ctypes.c_uint32),
    ("flags", ctypes.c_uint32),
    ("next", ctypes.POINTER(_Unicast)),
    ("address", _SocketAddress),
    ("prefix_origin", ctypes.c_int),
    ("suffix_origin", ctypes.c_int),
    ("dad_state", ctypes.c_int),
]


class _Adapter(ctypes.Structure):
    """Represent the stable IP_ADAPTER_ADDRESSES prefix through OperStatus."""


_Adapter._fields_ = [
    ("length", ctypes.c_uint32),
    ("index", ctypes.c_uint32),
    ("next", ctypes.POINTER(_Adapter)),
    ("adapter_name", ctypes.c_char_p),
    ("unicast", ctypes.POINTER(_Unicast)),
    ("anycast", ctypes.c_void_p),
    ("multicast", ctypes.c_void_p),
    ("dns_servers", ctypes.c_void_p),
    ("dns_suffix", ctypes.c_wchar_p),
    ("description", ctypes.c_wchar_p),
    ("name", ctypes.c_wchar_p),
    ("mac", ctypes.c_ubyte * 8),
    ("mac_length", ctypes.c_uint32),
    ("flags", ctypes.c_uint32),
    ("mtu", ctypes.c_uint32),
    ("kind", ctypes.c_uint32),
    ("status", ctypes.c_int),
]


def windows_adapters():
    """Enumerate Windows adapters using its read-only GetAdaptersAddresses API.

    Returns:
        list[dict]: Adapter name, description, interface type, status and IPv4 addresses.
    Exception:
        OSError: Windows cannot supply a stable adapter list after bounded buffer retries.
    """
    library = ctypes.WinDLL("iphlpapi.dll", winmode=SYSTEM32_DLL_SEARCH)
    query = library.GetAdaptersAddresses
    query.argtypes = [
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(_Adapter),
        ctypes.POINTER(ctypes.c_uint32),
    ]
    query.restype = ctypes.c_uint32
    size = ctypes.c_uint32(BUFFER_SIZE)
    for _ in range(BUFFER_RETRIES):
        buffer = ctypes.create_string_buffer(size.value)
        head = ctypes.cast(buffer, ctypes.POINTER(_Adapter))
        result = query(socket.AF_INET, SKIP_UNUSED_ADDRESSES, None, head, ctypes.byref(size))
        if result == NO_DATA:
            return []
        if result == BUFFER_OVERFLOW:
            continue
        if result != 0:
            raise OSError(result, "Windows could not enumerate local network adapters.")
        adapters = []
        current = head
        while current:
            adapter = current.contents
            addresses = []
            entry = adapter.unicast
            while entry:
                unicast = entry.contents
                if (
                    unicast.address.pointer
                    and unicast.address.length >= ctypes.sizeof(_IPv4)
                    and unicast.dad_state == ADDRESS_PREFERRED
                ):
                    address = ctypes.cast(unicast.address.pointer, ctypes.POINTER(_IPv4)).contents
                    if address.family == socket.AF_INET:
                        addresses.append(socket.inet_ntop(socket.AF_INET, bytes(address.address)))
                entry = unicast.next
            adapters.append(
                {
                    "name": adapter.name or "",
                    "description": adapter.description or "",
                    "kind": adapter.kind,
                    "status": adapter.status,
                    "addresses": addresses,
                }
            )
            current = adapter.next
        return adapters
    raise OSError("Network adapters changed repeatedly; retry startup or supply --ip explicitly.")


def select_windows_addresses(adapters):
    """Prefer usable Wi-Fi, phone USB and Ethernet over virtual or VPN interfaces.

    Args:
        adapters (list[dict]): Records returned by windows_adapters().
    Returns:
        tuple[str, ...]: Deduplicated usable IPv4 addresses in phone-friendly order.
    """
    choices = []
    for adapter in adapters:
        description = (adapter["name"] + " " + adapter["description"]).casefold()
        if (
            adapter["status"] != OPER_UP
            or adapter["kind"] not in {IF_ETHERNET, IF_WIFI}
            or any(name in description for name in VIRTUAL_NAMES)
        ):
            continue
        priority = (
            0
            if adapter["kind"] == IF_WIFI
            else 1
            if any(name in description for name in USB_NETWORK_NAMES)
            else 2
        )
        for value in adapter["addresses"]:
            try:
                address = ipaddress.IPv4Address(value)
            except ipaddress.AddressValueError:
                continue
            if not (
                address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast
            ):
                choices.append((priority, str(address)))
    return tuple(dict.fromkeys(address for _, address in sorted(choices)))


def discover_addresses():
    """Discover local IPv4 interfaces without a public service or installed runtime tools.

    Returns:
        tuple[str, ...]: Usable local interface addresses.
    Exception:
        ValueError: No usable interface was found; --ip can override discovery.
        OSError: Windows adapter discovery failed.
    """
    if sys.platform == "win32":
        addresses = select_windows_addresses(windows_adapters())
    else:
        found = set()
        try:
            for result in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                address = ipaddress.IPv4Address(result[4][0])
                if not (address.is_loopback or address.is_link_local or address.is_unspecified):
                    found.add(str(address))
        except socket.gaierror:
            pass
        addresses = tuple(sorted(found))
    if not addresses:
        raise ValueError(
            "No usable local network found. Connect Wi-Fi/Ethernet or supply --ip <computer-ip>."
        )
    return addresses
