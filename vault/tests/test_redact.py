"""The detector on cases its author thought of. The measured rates come from other people's cases: vault/measure.py.

Every secret here is made up, and put together at run time so that no scanner takes this file for a leak."""
import base64
import json
import random
import string

import pytest

from vault.redact import Cleaner, find, summary

rnd = random.Random(7)


def r(n, chars=string.ascii_letters + string.digits):
    return "".join(rnd.choice(chars) for _ in range(n - 3)) + "aZ7"


def clean(text, form="text", known=()):
    out, removed = Cleaner(form, known).feed(text.splitlines(keepends=True))
    return "".join(out), removed


KEY = "\n".join(base64.b64encode(rnd.randbytes(48)).decode() for _ in range(8))
BLOCK = "-----BEGIN OPENSSH " + "PRIVATE KEY-----\n" + KEY + "\n-----END OPENSSH " + "PRIVATE KEY-----"
G, A, S, H = "ghp" + "_" + r(36), "AKIA" + r(16, string.ascii_uppercase)[:13] + "Q7Z", "sk-" + "ant-api03-" + r(60), r(40)
CASES = [
    (f"remote: https://x-access-token:{G}@github.com/a/b.git", G),
    (f"export AWS_ACCESS_KEY_ID={A}", A),
    (f"Error: invalid key {S}.", S),
    ("DB_PASSWORD=correcthorse", "correcthorse"),
    ("DB_PASSWORD=ab$c(d)e;f", "ab$c(d)e;f"),
    ("postgres://app:Hunter2-x@db.internal:5432/app", "Hunter2-x"),
    ("curl -u admin:tr0ub4dor https://x.y/z", "tr0ub4dor"),
    ("mysql -h db -u root -pS3same! shop", "S3same!"),
    ("the staging password is Tulip-42-moon, please rotate", "Tulip-42-moon"),
    ("log in as maria / winter2031", "winter2031"),
    (f"curl -H 'Authorization: Bearer {H}' https://x.y", H),
    (f"Cookie: theme=dark; sid={H}", H),
    ('config = {"password": "blue car 77"}', "blue car 77"),
    ("  - name: DB_PASSWORD\n    value: tango9lima", "tango9lima"),
    (f"{{\\\"client_secret\\\": \\\"{H}\\\"}}", H),
    ("machine api.x.y login bob password n3tl1fy", "n3tl1fy"),
    ("localhost:5432:app:bob:s1lverfox", "s1lverfox"),
    ("CREATE USER bob WITH PASSWORD 'gr33ntea';", "gr33ntea"),
    ("echo 'f0rtytwo' | sudo -S ls", "f0rtytwo"),
    ("DB_PASSWORD      swordf1sh", "swordf1sh"),
    ("secret: " + base64.b64encode(b"password=opensesame99").decode(), base64.b64encode(b"password=opensesame99").decode()),
    ('db_password          = "pepper2024#Tango"', "pepper2024#Tango"),
    ("echo -n 'admin:sorrel.thunder.31' | base64", "sorrel.thunder.31"),
    ("root pw is still \"Meadow!Glacier84\", change it", "Meadow!Glacier84"),
    (f"Bearer pat{r(14)}.{'0a1b2c3d' * 8}", "0a1b2c3d" * 8),
    ("signing key: the pin is 89399323, touch it twice", "89399323"),
    ("id,login,pwd,office\n7,ann,Thistle1967,Lerwick\n8,bob,picklevelvet,Kirkwall\n", "picklevelvet"),
    ("la contraseña es Walnut-igloo-11, gracias", "Walnut-igloo-11"),
    ('send "Marmot49xnectar\\r"', "Marmot49xnectar"),
    ("passphrase for the key is \"violin sparrow paddle puffin\"", "violin sparrow paddle puffin"),
    ("staging admin, its marit / waffleKestrel93! thanks", "waffleKestrel93!"),
    ("my recovery codes:\n\n- vxzp8-6c07r\n- hcqcq-euspz\n- em5nn-di3dk\n", "hcqcq-euspz"),
    ("http_proxy=http://build:pT78XS.e34tde@proxy.example:3128", "pT78XS.e34tde"),
    ("Password (input is visible): Saffron?63489", "Saffron?63489"),
    (f'"SessionToken": "{r(576)}"', None),
    ("sqlplus yard/Cactus_755@DB @x.sql", "Cactus_755"),
    ("these too\n\nfvu2d-94qwo\nh4fai-4si35\n51hlw-ea7bo\njgkoe-666f4\n", "jgkoe-666f4"),
    ("seed phrase: " + " ".join(["apple", "river", "stone", "cloud", "tiger", "piano"] * 2), "apple river stone cloud"),
]


@pytest.mark.parametrize("text,secret", CASES)
def test_removed_from_text_and_from_json(text, secret):
    secret = secret or text.split('"')[3]
    assert secret not in clean(text)[0]
    line = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}})
    out, removed = clean(line, "jsonl")
    assert secret not in json.loads(out)["message"]["content"][0]["content"] and removed
    assert secret not in summary(removed)


KEPT = ["commit 888cb7b0c1d2e3f405162738495a6b7c8d9e0f11", "token = next(tokens)", "password = getpass.getpass()", "PASSWORD=$DB_PASSWORD",
        "Authorization: Bearer $TOKEN", "api_key: <your-key>", "def login(user: str, password: str) -> bool:", "max_tokens: 4096",
        "sha256:" + "ab12" * 16, "id 0b2e1c3a-9f7d-4c1e-8a55-1f2e3d4c5b6a", '"integrity": "sha512-' + base64.b64encode(rnd.randbytes(64)).decode() + '"',
        "src/components/UserProfileCard2/ProfileHeaderView.test.tsx", "https://example.com:8080/a@b", "author: jane smith", "The password must be long.",
        base64.b64encode(b"Hello world, this is a plain text.").decode(), "ssh-ed25519 " + "AAAAC3NzaC1lZDI1NTE5" + r(48), "tokenizer: cl100k_base",
        "secret_name: db-prod", "password_file: /run/secrets/db",
        "DNP-001   PASS        uncertainties fail", "7 PASS, 0 FAIL, 2 SKIPPED, with DNP-001 last", "spec-0000\nspec-0001\nspec-0002\nspec-0003\n", "x = total / widths**2 and 1.0 / 10.0**exp2", "usage: tool [--pass-env NAME] [--key-file x1y2z3a4b5]",
        "PASSWORD_MIN_LENGTH = 12", "JWT_SECRET=generate-with-openssl-rand-hex-32", "GIT_SHA=" + "ec4d75ab60" * 4, "STRIPE_PK=pk_" + "live_" + r(60)]


@pytest.mark.parametrize("text", KEPT)
def test_harmless_text_is_kept(text):
    assert clean(text)[0] == text


def test_private_key_blocks_whole_cut_and_split_over_pieces():
    for text in (BLOCK, BLOCK.replace("\n", "\\n"), "\n".join(f"  {i}\t{x}" for i, x in enumerate(BLOCK.split("\n"), 1)), BLOCK[:-60]):
        out = clean("before\n" + text + "\nafter the key\n")[0]
        assert not any(k in out for k in KEY.split("\n")), text
        assert out.startswith("before\n") and "after the key" in out
    lines = ("before\n" + BLOCK + "\nafter\n").splitlines(keepends=True)
    for cut in range(1, len(lines)):
        cleaner = Cleaner("text")
        out = "".join(cleaner.feed(lines[:cut])[0] + cleaner.feed(lines[cut:])[0])
        assert not any(k in out for k in KEY.split("\n")), cut
        assert out.endswith("after\n")
    talk = "the file starts with -----BEGIN RSA " + "PRIVATE KEY----- and then text\nmore talk here, nothing secret\n"
    assert "nothing secret" in clean(talk)[0]


def test_a_value_found_once_is_removed_everywhere():
    text = ["connecting with zebra-9-lamp\n", "DB_PASSWORD=zebra-9-lamp\n"]
    cleaner = Cleaner("text")
    assert "zebra-9-lamp" not in "".join(cleaner.feed(text)[0])
    out, removed = cleaner.feed(["again zebra-9-lamp and zebra-9-lamp\n"])
    assert "zebra" not in out[0] and [x.line for x in removed] == [3, 3] and {x.number for x in removed} == {1}
    assert "plum" not in clean("the word plumtree77 alone", known=("plumtree77",))[0]


def test_json_lines_stay_json_and_untouched_lines_stay_untouched():
    plain = '{"a": 1.50, "text": "nothing here \\u00e9", "n": [1, 2]}\n'
    assert clean(plain, "jsonl")[0] == plain
    secret = json.dumps({"env": [{"name": "API_TOKEN", "value": H}], "password": 90210777, "ok": True}) + "\n"
    out = json.loads(clean(secret, "jsonl")[0])
    assert H not in str(out) and "90210777" not in str(out) and out["ok"] is True
    twins = '{"note": "x", "password": "first-1-one", "password": "z"}\n'         # the parser would show only the second
    assert "first-1-one" not in clean(twins, "jsonl")[0]
    assert "first-1-one" not in clean('{"broken": "password=first-1-one\n', "jsonl")[0]


def test_ids_in_a_claude_code_log_are_kept():
    line = json.dumps({"uuid": r(30), "message": {"id": "msg_01" + r(22), "content": [{"type": "tool_use", "id": "toolu_01" + r(22)},
                      {"type": "thinking", "signature": base64.b64encode(rnd.randbytes(300)).decode()}]}})
    assert clean(line, "jsonl")[0] == line


def test_a_word_or_an_id_does_not_take_the_log_with_it():
    out = clean("password=uncertainties\nuncertainties here\n")[0]
    assert "uncertainties here" in out and "password=uncertainties" not in out
    uuid = "0b1c2d3e-1111-4222-8333-444455556666"
    lines = json.dumps({"sessionId": uuid, "message": {"content": f"API_KEY={uuid}"}}) + "\n" + json.dumps({"sessionId": uuid}) + "\n"
    rows = [json.loads(x) for x in clean(lines, "jsonl")[0].splitlines()]
    assert [x["sessionId"] for x in rows] == [uuid, uuid] and uuid not in rows[0]["message"]["content"]


def test_long_input_does_not_take_forever():
    import time
    start = time.process_time()
    for text in ("a" * 200_000, "A1b" * 70_000, "password " * 20_000, "://" * 60_000, "x-" * 100_000, "-----BEGIN RSA PRIVATE KEY-----\n" * 3000,
                 "pass=" * 40_000, " " * 200_000, "AUTH " * 40_000, "echo " * 40_000, "name: a" * 20_000, "apple " * 30_000, "wallet " * 20_000):
        t = time.process_time()
        find(text)
        assert time.process_time() - t < 6, (text[:10], time.process_time() - t)
    assert time.process_time() - start < 40
