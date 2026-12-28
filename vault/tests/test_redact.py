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


# -- found by independent attackers ------------------------------------------------------------------------------------------------------

E = "".join(f"SETTING_{i}=value number {i}\n" for i in range(40)) + "DB_PASSWORD=blue-Lamp-42\n"
B64, DER = base64.b64encode(E.encode()).decode(), base64.b64encode(b"\x30\x82\x04\xa4\x02\x01\x00\x02\x82\x01\x01" + rnd.randbytes(1200)).decode()
P, HEX, C32 = "blue-Lamp-42", r(64, "0123456789abcdef")[:-3] + "a07", r(32, string.ascii_lowercase + string.digits)
NUMBERS = json.dumps([rnd.randrange(256) for _ in range(64)])
DUMP = "\n".join(f"{o:08x}: {(d := E.encode()[-40:][o:o + 16]).hex(' ', 2)}  {d.decode().replace(chr(10), '.')}" for o in range(0, 40, 16))
FORMS = {
    "long base64 of settings": (B64, B64[600:700]), "wrapped base64 of settings": ("\n".join(B64[i:i + 76] for i in range(0, len(B64), 76)), B64[-40:-4]),
    "base64 of a private key": (f"data:\n  id_ed25519: {base64.b64encode(BLOCK.encode()).decode()}\n", base64.b64encode(BLOCK.encode()).decode()[200:260]),
    "a key as bare DER": (f"client-key-data: {DER}", DER[300:360]), "key bytes without a name": (f"blob {DER} end", DER[300:360]), "hex": (E[-60:].encode().hex(), P.encode().hex()), "xxd": (DUMP, "Lamp"),
    "netrc over lines": ("machine api.example.org\n  login ann\n  password tulipgarden\n", "tulipgarden"),
    "xml": (f"<password>{P}</password>", P), "plist": (f"<key>password</key>\n<string>{P}</string>", P),
    "html": (f'<input type="password" name="p" value="{P}">', P), "yaml block": (f"db:\n  password: >-\n    {P}\n", P),
    "coloured": (f"\x1b[1mDB_PASSWORD\x1b[0m=\x1b[32m{P}\x1b[0m", P), "nobody sees it": (G[:12] + "\u200b" + G[12:], G[12:]),
    "utf-16": (G.encode("utf-16le").decode(), "\0".join(G[10:30])), "cookie file": (f".example.org\tTRUE\t/\tTRUE\t1799999999\tsessionid\t{C32}", C32),
    "cookie row": (f"sessionid|{C32}|.example.org", C32), "made by openssl": ("$ openssl rand -hex 32\n" + HEX, HEX),
    "authenticator": ("type this into your authenticator: JBSWY3DPEHPK3PXPQK2LM7NA", "JBSWY3DPEHPK3PXPQK2LM7NA"),
    "authenticator, grouped": ("Your TOTP setup key: JBSW Y3DP EHPK 3PXP QK2L M7NA", "Y3DP EHPK"), "wallet as numbers": (NUMBERS, NUMBERS[20:80]),
    "php": ("define( 'DB_PASSWORD', 'i3@Om%k^1ZQ!FyxG' );", "i3@Om%k^1ZQ!FyxG"), "starts with a dollar": ("SECRET_KEY = '$7%**4tn5x8$xd2j$u+l9m4+2c1!@$5*fcw3br9^c'", "4tn5x8$xd2j"),
    "a key file shown": ("me@x:~$ cat config/master.key; echo\n" + HEX[:32], HEX[:32]),
    "reset link": (f"https://app.example.org/reset/{HEX[:40]}", HEX[:40]), "net use": (f"net use \\\\srv\\x /user:ann {P}", P),
    **{f"label {i}": (f"{label}{P}", P) for i, label in enumerate(["\u5bc6\u7801\u662f ", "\u5bc6\u7801\uff1a", "\u30d1\u30b9\u30ef\u30fc\u30c9: ", "password\uff1a", "\ube44\ubc00\ubc88\ud638: ",
       "\u092a\u093e\u0938\u0935\u0930\u094d\u0921: ", "\u0643\u0644\u0645\u0629 \u0627\u0644\u0645\u0631\u0648\u0631: "])},
}


@pytest.mark.parametrize("name", FORMS)
def test_forms_that_attackers_got_through(name):
    text, secret = FORMS[name]
    assert secret in text and secret not in clean(text)[0]
    line = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}})
    assert secret not in json.loads(clean(line, "jsonl")[0])["message"]["content"][0]["content"]


def test_look_alikes_of_those_forms_are_kept():
    picture = base64.b64encode(b"\x89PNG\r\n" + rnd.randbytes(900)).decode()
    certificate = base64.b64encode(b"\x30\x82\x04\xa4\x30\x82\x03\x8c" + rnd.randbytes(900)).decode()
    for text in (base64.b64encode(b"plain words, nothing else here. " * 60).decode(), picture, certificate, "plain words in hex".encode().hex(),
                 "<name>blue-Lamp-42</name>", "description: |\n  blue lamp 42 is the name\n", '<input type="text" value="blue-Lamp-42">', json.dumps(list(range(64))),
                 "https://github.com/a/b/commit/" + HEX[:40], "a\tb\tc\nd\te\tf\n", "cat deploy_key.pub\n\n$ git rev-parse HEAD\n" + HEX[:40],
                 '"secret_key_env": "STRIPE_SECRET_KEY" and ${STRIPE_SECRET_KEY:?missing}', "test_api_key::test_expired_token_is_rejected_with_401 FAILED", "PASSWORD=${X}", "password = $1",
                 "the authenticator app shows THESE CAPITAL WORDS HERE", "\u5bc6\u7801\u662f\u4ec0\u4e48"):
        assert clean(text)[0] == text


def test_text_under_the_name_of_an_id_is_searched_too():
    for key in ("id", "type", "version", "model", "role", "cwd", "slug", "signature", "text"):
        line = json.dumps({"message": {"content": [{"type": "tool_use", "name": "x", "input": {key: "DB_PASSWORD=" + P}}]}})
        assert P not in clean(line, "jsonl")[0], key
    typed = json.dumps({"type": "tool_use", "name": "fill", "input": {"selector": "#password", "text": "tulip-garden-seven"}})
    assert "tulip" not in clean(typed, "jsonl")[0]


def test_a_label_never_holds_a_part_of_a_secret():
    secret = "secret" + "_" + r(40)
    line = json.dumps({"toolUseResult": {"owners": {secret: "workspace production"}, "my-password-" + P: "quiet harbour"}})
    out, removed = clean(line, "jsonl")
    for text in (out, summary(removed), str(removed)):
        assert not any(secret[i:i + 8] in text for i in range(7, len(secret) - 8))
    assert "Lamp" not in str(removed) and "value of password" in str(removed)


def test_a_plain_word_left_elsewhere_is_reported():
    cleaner = Cleaner("text")
    out, removed = cleaner.feed(["DB_PASSWORD=sunflower\n", "logged in using sunflower fine\n", "sunflowers grow\n"])
    assert "sunflower fine" in out[1] and cleaner.left == {1: [2]}
    assert "WARNING: value #1" in summary(removed, cleaner.left) and "LEFT on log line 2." in summary(removed, cleaner.left)
    long = "correcthorse" + "batterystaple"                                        # nobody's ordinary word: it goes everywhere
    assert long not in clean(f"DB_PASSWORD={long}\nlogged in using {long} fine\n")[0]
    line = json.dumps({"sessionId": "sunflower", "text": "PASSWORD=sunflower and then sunflower"}) + "\n"
    cleaner = Cleaner("jsonl")
    cleaner.feed([line])
    assert cleaner.left == {1: [1]}


def test_a_known_value_goes_whole_even_if_only_a_part_looks_like_a_secret():
    known = "sunflower://ann:Tango" + "-77-x@y"
    assert clean(f"open {known} now", known=(known,))[0] == "open [removed: a value you named #1] now"


def test_searching_what_was_cleaned_finds_nothing_new():
    text = "\n".join([BLOCK, *(c for c, _ in CASES), *(c for c, _ in FORMS.values())])
    once = clean(text)[0]
    again = clean(once)
    assert [x for x in again[1] if x.kind == "private key"] == [] and len(again[1]) < 4, again[1]


def test_new_patterns_do_not_take_forever():
    import time
    for text in ("a" * 200_000 + "Z", ("ab" * 30 + "\n") * 5000 + "Z", ("aB3+" * 19 + "\n") * 4000 + "!", "00000000: " + "4142 " * 40_000, "<password>" * 20_000,
                 "<password " * 20_000, "password: |\n" * 10_000, "password: |\n" + "  a\n" * 50_000, "<input type=password " * 10_000, "https://a/reset/" * 10_000,
                 "totp " + "ABCD " * 40_000, "[" + "1," * 100_000, "machine x password" * 10_000, "id,password\n" * 10_000, "openssl rand\n" * 10_000,
                 "\u5bc6\u7801" * 50_000, "\x1b[0m" * 50_000, "a\tTRUE\t" * 20_000):
        t = time.process_time()
        find(text)
        assert time.process_time() - t < 6, (text[:20], time.process_time() - t)
