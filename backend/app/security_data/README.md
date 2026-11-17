# Offline common-password screening

Source: SecLists `Passwords/Common-Credentials/10k-most-common.txt` at commit
`913b327317496d062bcc7cace524aaad8a693be2`.
https://github.com/danielmiessler/SecLists/tree/913b327317496d062bcc7cace524aaad8a693be2

The upstream MIT licence is retained verbatim in LICENSE. The corpus is an offline
common/leaked-password screening list, not an exhaustive breached-password database.
No candidate is sent to any external service. Screening compares casefolded text;
hashing preserves the exact submitted password without normalization/truncation.

SHA-256 of the original bytes:
`68782d6a4a19a4768d5f15dd66bd534e7a33055cc755411e33f16d18c50fdcce`.

Updates require review of upstream revision/licence, replacement of the vendored
bytes and digest constant, and bounds/corpus regression tests. Do not update the
list at runtime. A missing or altered corpus fails password creation closed.
The data is included in the app wheel and Docker image.
