"""Runs the backend unit tests while recording every socket.connect/getaddrinfo target via sys.addaudithook.
Evidence that THIS CODE PATH (core + mock Ollama) only touches loopback. It does not cover Electron, ChromaDB, real Ollama or the OS."""
import sys, unittest, collections
seen = collections.Counter()
def hook(event, args):
    if event == "socket.connect":
        addr = args[1]; seen[("connect", str(addr[0]) if isinstance(addr, tuple) else str(addr))] += 1
    elif event == "socket.getaddrinfo":
        seen[("dns", str(args[0]))] += 1
sys.addaudithook(hook)
sys.path.insert(0, "."); suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
res = unittest.TextTestRunner(stream=open("/dev/null", "w")).run(suite)
print("tests run:", res.testsRun, "failures:", len(res.failures), "errors:", len(res.errors))
for (kind, target), n in sorted(seen.items()): print(f"{kind:8} {target:20} x{n}")
external = [t for (k, t) in seen if k == "connect" and not (t.startswith("127.") or t in ("::1", "localhost"))]
external_dns = [t for (k, t) in seen if k == "dns" and t not in ("127.0.0.1", "localhost")]
print("non-loopback connects:", external or "none"); print("non-local DNS lookups:", external_dns or "none")
