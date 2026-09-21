"""Read-only helper for investigating pool-like contracts missing Factory provenance."""

from carryscope.config import Settings
from carryscope.olp_monitor import POOL_CREATED_TOPIC, ArbitrumRPC, normalize_address

ADDRESSES = (
    "0x9fb4a6ffcb0f3c16bcde8eb9fb52cbcb03147b71",
    "0x99d2d1071373e4c8828c166d49a5cd54d871e5fa",
    "0xf54e7d2b5ad59121bcbf746c694575425757a42a",
)


def first_code_block(rpc: ArbitrumRPC, address: str, latest: int) -> int:
    low, high = 0, latest
    while low < high:
        midpoint = (low + high) // 2
        code = rpc.rpc("eth_getCode", [normalize_address(address), hex(midpoint)])
        if code in {None, "0x", "0x0"}:
            low = midpoint + 1
        else:
            high = midpoint
    return low


def main() -> None:
    rpc = ArbitrumRPC(Settings())
    try:
        latest = rpc.latest_block()
        for address in ADDRESSES:
            created = first_code_block(rpc, address, latest)
            logs = rpc.logs(None, [POOL_CREATED_TOPIC], created, created)
            matches = [
                log
                for log in logs
                if normalize_address(address)[2:] in str(log.get("data", "")).lower()
            ]
            code = str(rpc.rpc("eth_getCode", [normalize_address(address), hex(created)]))
            print(
                {
                    "address": address,
                    "first_code_block": created,
                    "proxy_code": code,
                    "pool_created_matches": matches,
                }
            )
    finally:
        rpc.close()


if __name__ == "__main__":
    main()
