"""Generate a Web Push VAPID key pair for PlantCare.

Run: py generate_vapid_keys.py
Keep vapid_private.pem private and out of GitHub.
"""
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

private_key = ec.generate_private_key(ec.SECP256R1())
public_bytes = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.X962,
    format=serialization.PublicFormat.UncompressedPoint,
)
private_pem = private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
)
with open("vapid_private.pem", "wb") as file:
    file.write(private_pem)
public_key = base64.urlsafe_b64encode(public_bytes).rstrip(b"=").decode("ascii")
print("VAPID_PUBLIC_KEY=" + public_key)
print("Private key saved to vapid_private.pem (keep this file secret; do not upload it to GitHub).")
