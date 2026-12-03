"""M1 round 2: why Python's default TLS trust fails intermittently for api.github.com on Windows.
Read-only: TLS handshakes to a public host and reads of the Windows certificate stores. Nothing is
installed or changed; certificate verification is never disabled.

    .venv\\Scripts\\python spikes\\m1\\models\\tls_trust_probe.py [host]

1. Runs one fresh Python process per hash seed (1..8, twice each) with the default trust.
2. Lists 'USERTrust ECC Certification Authority' certificates in the CA and ROOT stores.
3. Under a failing seed: default trust vs ROOT only vs CA+ROOT minus the AAA-issued cross-cert vs certifi.
Writes spikes/m1/results/tls_trust_probe.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results" / "tls_trust_probe.json"

ONE = """
import socket, ssl, sys
try:
    s = socket.create_connection((sys.argv[1], 443), timeout=10)
    ssl.create_default_context().wrap_socket(s, server_hostname=sys.argv[1]).close(); print("ok")
except ssl.SSLCertVerificationError as e:
    print("fail: " + e.verify_message)
"""

VARIANTS = """
import hashlib, json, socket, ssl, sys
host = sys.argv[1]
def certs(store):
    return [d for d, e, t in ssl.enum_certificates(store) if e == "x509_asn" and (t is True or ssl.Purpose.SERVER_AUTH.oid in t)]
def issuer_cn(der):
    import tempfile, os
    f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False); f.write(ssl.DER_cert_to_PEM_cert(der)); f.close()
    try:
        d = ssl._ssl._test_decode_cert(f.name)
    finally:
        os.remove(f.name)
    return dict(x[0] for x in d["subject"]).get("commonName"), dict(x[0] for x in d["issuer"]).get("commonName"), d["notAfter"]
root, ca = certs("ROOT"), certs("CA")
usertrust = []
for store, items in (("CA", ca), ("ROOT", root)):
    for d in items:
        subject, issuer, not_after = issuer_cn(d)
        if subject == "USERTrust ECC Certification Authority":
            usertrust.append({"store": store, "issuer": issuer, "not_after": not_after, "sha1": hashlib.sha1(d).hexdigest()})
cross = {u["sha1"] for u in usertrust if u["issuer"] != u.get("store") and u["issuer"] == "AAA Certificate Services"}
def ctx_from(ders):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for d in ders:
        c.load_verify_locations(cadata=d)
    return c
variants = {"default": ssl.create_default_context(), "ROOT only": ctx_from(root),
            "CA+ROOT minus AAA-issued cross-cert": ctx_from([d for d in ca if hashlib.sha1(d).hexdigest() not in cross] + root)}
try:
    import certifi
    variants["certifi"] = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    pass
out = {}
for name, ctx in variants.items():
    try:
        with socket.create_connection((host, 443), timeout=10) as s, ctx.wrap_socket(s, server_hostname=host):
            out[name] = "ok"
    except ssl.SSLCertVerificationError as e:
        out[name] = "fail: " + e.verify_message
print(json.dumps({"usertrust_ecc_certificates": usertrust, "variants": out}))
"""


def main() -> None:
    host = sys.argv[1] if len(sys.argv) > 1 else "api.github.com"
    seeds = {}
    for seed in range(1, 9):
        env = dict(os.environ, PYTHONHASHSEED=str(seed))
        seeds[seed] = [subprocess.run([sys.executable, "-c", ONE, host], env=env, capture_output=True, text=True).stdout.strip()
                       for _ in range(2)]
    failing = next((s for s, r in seeds.items() if r[0].startswith("fail")), None)
    variants = None
    if failing is not None:
        env = dict(os.environ, PYTHONHASHSEED=str(failing))
        variants = json.loads(subprocess.run([sys.executable, "-c", VARIANTS, host], env=env, capture_output=True, text=True).stdout)
    result = {"host": host, "python": sys.version.split()[0], "per_seed_two_runs": seeds,
              "deterministic_per_seed": all(r[0] == r[1] for r in seeds.values()), "failing_seed_used": failing,
              "under_failing_seed": variants}
    RESULTS.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
