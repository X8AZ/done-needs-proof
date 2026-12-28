"""Finds likely secrets in a session log and takes them out before anything is locked.

It works by shape and by context: known token formats, names such as `password` next to a value, login headers, private-key
blocks, and long random-looking strings. That is guessing. It removes some harmless text and it misses some secrets; the
README gives the measured rates. Personal data (names, addresses, card numbers) is NOT looked for.

`Cleaner` is fed the log piece by piece. A value found once is also removed wherever else it stands from then on.
"""

from __future__ import annotations

import base64
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Removed:
    """One removal, described without a single character of the secret, so that this list is safe to keep."""
    line: int           # in the session log, counted from 1
    kind: str
    length: int
    number: int         # the same number means the same value

    def as_dict(self) -> dict:
        return asdict(self)


# -- judging a value ------------------------------------------------------------------------------------------------------

DULL = set("""none null nil true false undefined yes no on off str string bytes int integer bool boolean any object optional
    text char varchar required missing empty unset set default hidden secret password passwd token key value admin user root
    username test example changeme change_me placeholder redacted removed masked todo tbd n/a self this function return
    await new import const let var os sys env config settings request response input prompt getpass sensitive bearer basic
    append store_true store_false""".split())
PLACEHOLDER = re.compile(r"""^[$%]|^\W*$|^(.)\1+$|^[<\[{(].*[>\]})]$|^\{\{|[xX*•.]{4,}|(?i:^(?:<|\[)?(?:your|my|some|insert|enter|the)[-_ ])|
    (?i:example$|placeholder|redacted|\bremoved\b|changeme|change-me|replace[-_ ](?:me|with|this)|not[-_ ]?a[-_ ]?real|dummy|generate[-_ ]with)""", re.X)
CODE = re.compile(r"^[A-Za-z_]\w*(?:(?:\.|->|::)[A-Za-z_]\w*)+$|^(?:os|process|self|this|config|settings|env|secrets|vars|args)\b[.\[(]")
IDS = re.compile(r"^(?:toolu|srvtoolu|msg|req|session|cse|file|trig|env|event|chatcmpl|resp|run|thread|asst|call)[_-]")
SUMS = re.compile(r"(?:(?:sha(?:1|224|256|384|512)|md5|h1|blake2b|blake3)[-:=]|\betag\\*[\"']?: ?(?:W/)?\\*[\"']?|public[-_ ]?key\W{1,6}|image/\w{3,8};base64,)$", re.I)
PUBLIC = re.compile(r"^(?:pk_(?:live|test)_|AC[0-9a-f]{32}$|age1|ssh-|AAAA[BCE]|iVBORw0KG|/9j/|R0lGOD)|/AC[0-9a-f]{32}\b")        # made to be shown around
PROMPT = re.compile(r"^[\w.-]+@[\w.-]+:\S*[$#%>]$")


def dull(v: str) -> bool:
    return v.lower().strip("\"'`,;:.!?") in DULL or bool(PLACEHOLDER.search(v) or CODE.match(v) and sum(c.isdigit() for c in v) < 3 or PUBLIC.search(v) or PROMPT.match(v))


def classes(v: str) -> str:
    return "".join("a" if c.islower() else "A" if c.isupper() else "0" if c.isdigit() else "." for c in v)


def changes(v: str) -> float:
    c = classes(v)
    return sum(x != y for x, y in zip(c, c[1:])) / max(len(c) - 1, 1)


def random_looking(v: str, least: int = 20) -> bool:
    """Upper case, lower case and digits, changing all the time: words and paths do not do that, keys do."""
    if len(v) < least or IDS.match(v) or PUBLIC.search(v):
        return False
    c = classes(v)
    if not {"a", "A", "0"} <= set(c):
        return False
    parts = [p for p in re.split(r"[/_.\-+=~]", v) if p]
    if sum(len(p) for p in parts if re.fullmatch(r"[A-Z]?[a-z]{2,}|[A-Z]{3,}|\d+", p)) > len(v) * 0.35:
        return False                                            # mostly whole words: a path or a long name
    return changes(v) >= 0.36 and len(set(v)) >= min(12, len(v) * 0.5)


def tokenish(v: str) -> bool:
    """Good enough when a name such as `token` or `api_key` stands in front of it."""
    if len(v) < 8 or IDS.match(v) or re.fullmatch(r"[\d.,:%+-]+|v?\d+(?:\.\d+)+\S*", v):
        return False
    if "/" in v and re.search(r"(?:^|/)[a-z_.-]{3,}(?:/|$)", v) and not random_looking(v, 16):
        return False
    letters, digits = sum(c.isalpha() for c in v), sum(c.isdigit() for c in v)
    return bool(letters and digits >= 2) or random_looking(v, 12) or (len(v) >= 24 and len(set(v)) >= 12 and "_" not in v
                                                                      and "-" not in v and "." not in v)


# -- known formats: (kind, one of these must be in the text, the pattern) --------------------------------------------------------

B = r"(?<![A-Za-z0-9])"
FORMATS = [(kind, needles, re.compile(p)) for kind, needles, p in [
    ("age secret key", ("AGE-SECRET-KEY-",), r"AGE-SECRET-KEY-[A-Z0-9-]{20,}"),
    ("AWS key id", ("AKIA", "ASIA", "ABIA", "ACCA"), B + r"(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}(?![A-Za-z0-9])"),
    ("GitHub token", ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_"), r"(?:gh[pousr]_|github_pat_)[\w.-]{20,}"),
    ("GitLab token", ("gl",), B + r"gl(?:pat|dt|rt|rtr|cbt|ptt|ft|soat|agent|oas|ffct|imt)-[\w.-]{16,}"),
    ("Slack token", ("xox", "xapp-"), r"xox[a-z](?:\.xox[a-z])?-[\w.%-]{10,}|xapp-[\w-]{10,}"),
    ("webhook address", ("hooks.slack.com", "/api/webhooks/", "webhook.office.com", "hooks.zapier.com"),
     r"(?:hooks\.slack\.com/(?:services|workflows|triggers)/|/api/webhooks/|webhook\.office\.com/|hooks\.zapier\.com/hooks/catch/)([\w/@.-]{15,})"),
    ("Stripe key", ("_live_", "_test_", "whsec_"), B + r"(?:[sr]k_(?:live|test)_[A-Za-z0-9]{10,}|whsec_[\w+/=-]{16,})"),
    ("API key (sk-)", ("sk-",), B + r"sk-(?=[\w-]*\d)[\w-]{18,}"),
    ("Google key", ("AIza", "ya29.", "GOCSPX-", "1//0", "AQ.A"),
     B + r"(?:AIza[\w-]{30,}|ya29\.[\w.-]{20,}|GOCSPX-[\w-]{20,}|1//0[\w-]{25,}|AQ\.A[\w-]{30,})"),
    ("Telegram bot token", (":AA",), B + r"\d{8,10}:AA[\w-]{30,}"),
    ("Discord token", (".",), B + r"[MNO][\w-]{23,27}\.[\w-]{6}\.[\w-]{27,}"),
    ("SendGrid key", ("SG.",), B + r"SG\.[\w-]{16,}\.[\w-]{16,}"),
    ("Twilio key", ("SK",), B + r"SK[0-9a-f]{32}(?![0-9a-f])"),
    ("Mailgun key", ("key-",), B + r"key-[0-9a-f]{32}(?![0-9a-f])"),
    ("Mailchimp key", ("-us",), B + r"[0-9a-f]{32}-us\d{1,2}(?!\w)"),
    ("Azure key", ("Q~",), B + r"[\w.~-]{3}\dQ~[\w.~-]{30,}"),
    ("JSON web token", ("eyJ",), r"(?:ops_)?eyJ[\w-]{8,}(?:\.[\w-]{4,}={0,2}){1,4}|ops_eyJ[\w-]{20,}={0,2}"),
    ("service token", ("_", "-", "."), B + r"""(?:
        (?:npm|hf|gsk|r8|dckr_pat|dckr_oat|do[opr]_v1|shp(?:at|ss|ca|pa)|sbp|sb_secret|lin_api|lin_oauth|ntn|sntry[su]|ph[xc]|
        glsa|glc|figd|fig[ou]|pul|pscale_(?:tkn|pw|oauth)|lsv2_(?:pt|sk)|nfp|vc[pkair]|cfut|cfat|cfk|CCIPAT|bk[uc]a|rnd|rubygems|CLOJARS|
        tgp_v1|tfp|key|sk|rk|ek|api|apify_api|PMAK|duffel_(?:test|live)|flwseck|sq0(?:csp|atp|idp)|whk|oy2|cio|akm|wandb_v1|secret)_[A-Za-z0-9_=-]{16,}
        |(?:pypi|nvapi|pplx|xai|tvly|fw|dapi|NRAK|PMAK|CFPAT|sq0csp|sq0atp|tskey-[a-z]+|p8e|rpa|dp\.[a-z]{2})-[\w-]{16,}
        |dapi[0-9a-f]{32}|hv[sbr]\.[\w-]{20,}|dp\.[a-z]{2,5}\.[\w.-]{20,}|AT(?:ATT|CTT|BB|STT)[\w=-]{16,}|AKCp[A-Za-z0-9]{16,}
        |pat[A-Za-z0-9]{14}\.[0-9a-f]{40,}|EAA[A-Za-z0-9]{30,}|EZ[AT]K[a-f0-9]{30,}|fm[12]_[\w+/=-]{20,}|[A-Za-z0-9]{14}\.atlasv1\.[\w-]{30,}|sl\.[\w-]{60,})"""),
]]
FORMATS[-1] = (*FORMATS[-1][:2], re.compile(FORMATS[-1][2].pattern, re.X))

# -- names next to values ---------------------------------------------------------------------------------------------------

STRONG = r"""(?:passw(?:or)?d|passwd|passphrase|passcode|(?<![a-z])pwd(?![a-z])|(?<![a-z])pass(?![a-z])|(?-i:(?<=[a-z])(?:Pass|Pwd)(?![a-z]))|(?<![a-z])psk(?![a-z])
    |secret(?!ar|e|ion))"""
MEDIUM = r"""(?:token(?!iz)|api[-_ ]?key|(?:access|account|private|public_secret|encrypt(?:ion)?|signing|master|license|service|deploy|admin|auth|app|write|read|
    storage|project|client|server|root|shared|hmac|aes|jwt|crypto|cipher|consumer|subscription|instrumentation|routing|integration|ssh)[-_ ]?key|credentials?
    |(?<![a-z])creds?(?![a-z])|(?<![a-z])auth(?![a-z])|(?<![a-z])sig(?:nature)?(?![a-z])|session[-_]?(?:id|key)|(?<![a-z])sid(?![a-z])|cookie|bearer|webhook
    |(?<![a-z])salt(?![a-z])|pepper|(?<![a-z])otp(?![a-z])|(?<![a-z])seed(?![a-z])|connection[-_ ]?string|(?<![a-z])dsn(?![a-z])|private)"""
HARMLESS_TAIL = re.compile(r"""^s?(?:[-_ .](?:min|max|default|reset|minimum|maximum))?[-_ .]?(?:count|type|limit|budget|name|file|filename|path|dir|length|len|size|usage|expir\w*|ttl|age|url|uri|endpoint|field|label|id|ids
    |version|policy|method|mode|provider|required|enabled|manager|store|class|arn|ref|env|var|fp|fingerprint|hint|rotation|created|updated|at|scope|scopes|index|per)s?$""",
    re.X | re.I)
QUOTE = r"""\\*["'`]"""
ASSIGN = re.compile(rf"""(?ix)
    (?P<name>(?P<strong>{STRONG})|{MEDIUM})(?P<tail>[\w.-]{{0,40}}?)
    (?:{QUOTE})?\]?[ \t]{{0,40}}(?::\s?[A-Za-z_][\w\[\], |]{{0,30}}?\s?=(?!=)|=>|:=|={{1,3}}|::?|<-)[ \t]{{0,20}}
    (?:[A-Za-z]{{1,2}}(?=["']))?
    (?:(?P<q>{QUOTE})(?P<quoted>[^\n]{{3,4000}}?)(?P=q)|(?P<bare>[^\s"'`,;<>(){{}}\[\]\\|]{{4,}}))""")
ENV_LINE = re.compile(r"""(?m)(?:^|(?<=[\s"'`]))(?P<name>[A-Z][A-Z0-9_]{2,60})=(?!["'`\s])(?P<bare>[^\s\\]{4,}?)(?=["'`]?(?:\\|\s|$))""")
SECRET_ENV = re.compile(r"PASS(?!ED|ES|THR)|PWD.|SECRET|TOKEN|_KEY$|KEY_|APIKEY|CREDENTIAL|AUTH(?!OR)|_PSK|DSN|_PAT$|COOKIE|SALT|_SK$|^PGPASS|_PW$")
FLAG = re.compile(rf"""(?ix)(?<![\w-])--?(?P<name>(?:[a-z0-9]+[-_])*(?P<strong>passw(?:or)?d|passwd|passphrase|pass|secret|pw)(?:[-_][a-z]+)*
    |(?:[a-z0-9]+[-_])*(?:token|api[-_]?key|access[-_]?key|auth|key|credential)(?:[-_][a-z]+)*)(?:\s+|=)
    (?:(?P<q>{QUOTE})(?P<quoted>[^\n]{{3,200}}?)(?P=q)|(?P<bare>[^\s"'`\\|;-][^\s"'`\\|;]{{3,}}))""")
PROSE = re.compile(rf"""(?ix)\b(?P<strong>password|passwd|passphrase|passcode|pass|pw|pwd|pin|secret|creds?|credentials?|login|token|key)\b
    (?:[^\n:=]{{0,40}}?(?:\b(?:is|was|to|are|as|now|use|with)\b|:|=|->)|\s)\s{{0,3}}(?:(?:still|now|currently|just|actually|probably|again|set\sto)\s)?
    (?:(?P<q>{QUOTE})(?P<quoted>[^\s"'`]{{4,100}})(?P=q)|(?P<bare>[^\s"'`<>\\]{{4,100}}))""")
PAIR = re.compile(r"(?i)\b(?:login|log in|creds?|credentials?|sign in|user(?:name)?|account)\b[^\n/]{0,50}?[\w.@+-]{2,}\s{0,2}/\s{0,2}([^\s\"'`<>\\/]{5,60})(?=[\s\"'`\\),.]|$)")
DEFAULT = re.compile(rf"""(?ix)\b(?:get|getenv|env|config|setdefault|getproperty|getordefault|fetch)\(\s*{QUOTE}(?P<name>[\w.-]{{2,60}}){QUOTE}\s*,\s*(?P<q>{QUOTE})(?P<quoted>[^\n]{{4,300}}?)(?P=q)""")
AS_PASSWORD = re.compile(r"""(?i)["'`]?(?P<bare>[^\s"'`]{6,60})["'`]?,?\s(?:as|is|for|was)\s(?:the|my|your|our|its|a)\s(?:\w+\s){0,2}(?:password|passphrase|passcode|pin|secret)\b""")
WORDS = re.compile(r"""(?i)\bpass(?:phrase|word)\b[^\n:=]{0,40}?(?:\bis\b|:)\s{1,2}["'`]?((?:[A-Za-z0-9'-]+ ){3,9}[A-Za-z0-9'-]*\d[A-Za-z0-9'-]*)(?=["'`.,;(\n]| \(|$)""")
CODES = re.compile(r"(?i)\b(?:recovery|backup|2fa|mfa|one[- ]time|emergency)[-_ ]?(?:codes?|keys?)\b[^\n]*\n\s{0,4}((?:[ \t>*|\d.)-]{0,6}[a-z0-9]{4,10}(?:[- ][a-z0-9]{4,10}){0,3}[ \t]*(?:\n|$)){2,20})")
TYPED = re.compile(r"""(?m)^(?:[\w./-]*sh: (?:line )?(?:\d+: )?)?([^\s:"'`]{8,64}): (?:command )?not found""")
CODE_LIST = re.compile(r"(?m)(?:^[ \t>*-]{0,6}[a-z0-9]{4,6}-[a-z0-9]{4,6}[ \t]*(?:\n|\Z)){4,}")
FOREIGN = re.compile(r"""(?i)(?:contrase[nñ]a|clave|passwort|kennwort|mot de passe|senha|palavra-passe|wachtwoord|lösenord|adgangskode|passord|has[lł]o|пароль)
    \b[^\n]{0,30}?(?:\b(?:es|est|ist|é|is|är|er|to|to jest)\b|[:=—-])\s*["'`«]?([^\s"'`»]{5,60})""", re.X)
QUOTED_WORDS = re.compile(r"""(?i)\bpass(?:phrase|word)\b[^\n"]{0,40}?(?:\bis\b|:)\s{1,2}(["'`])([^"'`\n]{8,120})\1""")
BARE_PAIR = re.compile(r"""(?<![\w/])[\w.@-]{2,40} / ([^\s"'`<>/\\]{8,60})""")
CSV_HEAD = re.compile(r"""(?mi)^[^\n,;\t]{0,60}?(?:[\w "-]*[,;\t])*"?(?:password|passwd|pwd|pass|secret|token|api_?key)"?(?:[,;\t][\w "-]*)*$""")
LONE_WORDS = re.compile(r"""(?m)(?:^|["'`])((?:[a-z]{3,8} ){11,23}[a-z]{3,8})(?=["'`]|\s*$)""")
TABLE = re.compile(r"""\b(?P<name>[A-Z0-9_]{0,50}(?:PASSWORD|_PASS|SECRET|TOKEN|KEY|CREDENTIALS?)[A-Z0-9_]{0,50}(?=["'`]?(?:[ ]{2}|\t|[ ]?[|│]))|[a-z0-9_]{0,50}(?:password|passwd|secret|token|api_key)[a-z0-9_]{0,50}(?=["'`]?\s{0,30}[|│]))["'`]?(?:\s*[|│]\s*|[ ]{2,}|\t+)["'`]?(?P<bare>[^\s"'`|│\\]{6,})""")
NAMED_ENTRY = re.compile(rf"""(?ix)\b(?:name|key|parametername)(?:{QUOTE})?\s*[:=]\s*(?:{QUOTE})?(?P<name>[\w./-]{{2,80}})(?:{QUOTE})?\s*,?\s*(?:\\n|\n)?[\s-]*
    (?:{QUOTE})?(?:value|stringvalue|parametervalue)(?:{QUOTE})?\s*[:=]\s*(?:(?P<q>{QUOTE})(?P<quoted>[^\n]{{3,400}}?)(?P=q)|(?P<bare>[^\s"'`,;\\]{{3,}}))""")
HEADER = re.compile(rf"""(?ix)\b(?:proxy-)?authorization(?:{QUOTE})?\s*[:=,]\s*(?:{QUOTE})?(?:(?:bearer|basic|token|apikey|api-key|digest|key|negotiate|splunk|bot|ssws)\s+)?
    (?P<bare>[^\s"'`\\]{{6,}})""")
BEARER = re.compile(r"(?i)\b(?:bearer|basic)\s+([\w.~+/=-]{8,})")
COOKIE = re.compile(r"""(?i)\b(?:set-)?cookie\\*["']?\s*[:=]\s*(?:b?\\*["'])?((?=[^\n"'`\\=]{0,200}=)[^\n"'`\\]{8,8000})""")
CUSTOM_HEADER = re.compile(r"""(?i)\bx-[\w-]{0,40}?(?:key|token|auth|secret|signature|password)[\w-]{0,40}\\*["']?\s*[:=]\s*\\*["']?([^\s"'`\\]{6,})""")
URL_LOGIN = re.compile(r"""\b[A-Za-z][\w+.-]{0,30}://(?P<user>[^\s/:@"'`<>\\]{0,200}):(?!\d{2,5}/)(?P<bare>[^\s"'`<>\\/]{2,400}|[^\s"'`<>\\]{2,80}?)@(?=[\w.\[$%-])""")
URL_USER = re.compile(r"""://([\w.-]{16,})(?::x-oauth-basic|:)?@""")
QUERY = re.compile(r"""(?i)[?&;](?:[\w-]*(?:token|key|secret|password|passwd|signature|credential)|sig|auth|code|pwd|sid|jwt)=([^&\s"'`#<>\\]{8,})""")
COMMANDS = [(kind, needle, re.compile(p)) for kind, needle, p in [
    ("login in a command", "-u", r"""(?<=\s)(?:-u|--user|--creds)[ =]?["']?[^\s:"'/]+:(?!\d+(?:\s|$))([^\s"'\\]{3,})"""),
    ("password in a command", "-p", r"""\b(?:mysql\w*|mariadb\w*|sshpass|mongo\w*|docker login|podman login|7z\w?|plink|pscp|rar|unrar|az login)\b[^\n|;]{0,300}?\s-p[ ]?["']?([^\s"'\\-][^\s"'\\]{2,})"""),
    ("password in a command", "-P", r"""\b(?:zip|unzip|sqlcmd|bcp|sqsh)\b[^\n|;]{0,300}?\s-P[ ]?["']?([^\s"'\\-][^\s"'\\]{2,})"""),
    ("password in a command", "-a", r"""\bredis-cli\b[^\n|;]{0,300}?\s-a[ ]?["']?([^\s"'\\]{3,})"""),
    ("password in a command", "-w", r"""\b(?:ldap\w+|security)\b[^\n|;]{0,300}?\s-w[ ]?["']?([^\s"'\\]{3,})"""),
    ("password in a command", "htpasswd", r"""\bhtpasswd\s+-\w*b\w*\s+(?:\S+\s+)?\S+\s+["']?([^\s"'\\]{3,})"""),
    ("password in a command", "|", r"""\b(?:echo|printf)\s+(?:-n\s+)?["']?([^\n"'|]{4,100}?)(?:\\n)?["']?\s*\|\s*(?:sudo\s+-S|sudo -\w*S|docker login|podman login|gh auth login|helm registry login|kinit|passwd|cryptsetup|su\b)"""),
    ("password in a command", "base64", r"""\becho\s+(?:-n\s+)?["']?[\w.@+-]{1,64}:([^\n"'|]{4,100}?)["']?\s*\|\s*(?:openssl\s+)?base64"""),
    ("password in a command", "chpasswd", r"""(?<![\w.-])[\w.-]{1,64}:([^\s"'|\\]{3,200})["']?\s{0,9}\|\s{0,9}(?:sudo\s+)?chpasswd"""),
    ("password in a command", "pass:", r"""\bpass:([^\s"'\\]{4,})"""),
    ("password in a command", "AUTH", r"""(?m)(?:^|[>\s])AUTH\s+(?:\w+\s+)?["']?([^\s"'\\]{6,})"""),
    ("password in a command", "send", r"""\bsend\s+(?:--\s+)?\\*["'](?=[^"'\\\s]*\d)(?=[^"'\\\s]*[A-Za-z])([^"'\\\s]{6,60})\\+[rn]"""),
    ("password at a prompt", ":", r"""(?im)^[^\n:]{0,60}\b(?:password|passphrase|passcode)\b[^\n:]{0,60}:[ \t]+(?=\S*[\d!#$%&*?])(?=\S*[a-z])(\S{5,60})[ \t]*$"""),
    ("password in a command", "/", r"""\b(?:sqlplus|expdp|impdp|rman|sqlldr)\b[^\n]*?\s["']?\w+/([^\s"'@/]{3,60})@"""),
    ("password in a mail login", "334 ", r"""(?m)^[^\n]{0,12}334 UGFzc3dvcmQ6[^\n]*\n[^\w\n]{0,12}(?:C: )?([A-Za-z0-9+/=]{4,})"""),
    ("password typed as a name", "nvalid user", r"""\b[Ii]nvalid user (?=\S*[A-Z!#$%&*?])(?=\S*\d)([^\s\\]{8,64}) from\b"""),
    ("wallet private key", "0x", r"""\b(?:accounts?|mnemonic|deployer|signer|wallet|key)\w*\\*["']?\s*[:=]\s*\[?\s*\\*["']?(0x[0-9a-fA-F]{64})\b"""),
    ("password in SQL", "'", r"""(?i)\b(?:identified\s+(?:with\s+\w+\s+)?by|password)\s*(?:=\s*)?(?:password\s*\(\s*)?\\*'([^'\n]{3,100}?)\\*'"""),
    (".pgpass line", ":", r"""(?m)(?:^|["'`\s])[\w.*-]+:(?:\d{4,5}|\*):[\w.*-]+:[\w.*@-]+:([^\s"'`:/\\]{4,})(?=["'`\\]|\s|$)"""),
]]
KEY_ALONE = re.compile(r"""(?i)(?<![a-z])key\\*["'`]?\]?\s{0,3}(?:[:=]|=>)\s{0,3}\\*["'`]?((?:0x)?[\w+/=-]{32,})""")
SEED = re.compile(r"(?i)\b(?:seed|mnemonic|recovery|backup|wallet)\b[^\n]{0,60}?((?:\b[a-z]{3,8}\b[ ,]+){11,23}\b[a-z]{3,8}\b)")
HEX_KEY = re.compile(r"(?i)\b(?:private|secret|wallet|signing|encryption|aes|hmac)\b[^\n]{0,40}?\b((?:0x)?[0-9a-f]{32,128})\b")
LONG = re.compile(r"[A-Za-z0-9_+/=~-]{20,}")
BASE64 = re.compile(r"[A-Za-z0-9+/_-]{16,}={0,2}")

# -- private keys: whole blocks, and blocks with one end missing ------------------------------------------------------------------

KEY_BEGIN = re.compile(r"-----BEGIN (?:[A-Z0-9 ]{0,30})PRIVATE KEY(?: BLOCK)?-----|PuTTY-User-Key-File-\d:|-----BEGIN OPENSSH PRIVATE KEY-----")
KEY_END = re.compile(r"-----END (?:[A-Z0-9 ]{0,30})PRIVATE KEY(?: BLOCK)?-----|Private-MAC: ?[0-9a-f]+")
KEY_LINE = re.compile(r"^[\s>+|│\-\"']*(?:\d+[\t→:|]\s*)?(?:[A-Za-z0-9+/=]{4,}|[A-Z][\w-]+: [^\n]*|)[\s\"',\\+]*$")
PUBLIC_BLOCK = re.compile(r"-----BEGIN (?:CERTIFICATE|[A-Z ]*PUBLIC KEY(?: BLOCK)?|PGP (?:SIGNATURE|MESSAGE)|SSH SIGNATURE|AGE ENCRYPTED FILE)[A-Z ]*-----.*?(?:-----END|\Z)", re.S)


def key_blocks(text: str) -> list[tuple[int, int, bool]]:
    """(from, to, whether the block is still open at the end of the text)."""
    out, at = [], 0
    while m := KEY_BEGIN.search(text, at):
        end = KEY_END.search(text, m.end(), m.end() + 20100)
        if end:
            out.append((m.end(), end.start(), False))
            at = end.end()
            continue
        at = stop = m.end()
        for line in text[m.end():].splitlines(keepends=True):
            if not KEY_LINE.match(line.replace("\\n", "")) and stop > m.end():
                break
            if stop == m.end() and not KEY_LINE.match(line.replace("\\n", "")):
                break
            stop += len(line)
        if text[at:stop].strip():
            out.append((at, stop, stop == len(text)))
        elif stop == len(text):
            out.append((stop, stop, True))
        at = max(stop, at)
    return out


# -- putting it together ------------------------------------------------------------------------------------------------------

def secret_name(name: str) -> str:
    """"strong", "medium" or "": how much a name such as DB_PASSWORD says that its value is a secret."""
    for word, pattern in (("strong", STRONG), ("medium", MEDIUM)):
        m = re.search(pattern, name, re.I | re.X)
        if m and not HARMLESS_TAIL.match(name[m.end():]):
            return word
    return ""


def worth(v: str, strong: bool, quoted: bool, after: str = "", name: str = "") -> bool:
    """Is this value, standing next to such a name, likely to be a secret?"""
    if dull(v):
        return False
    if re.search(r"^\w+[(\]]$", v):
        return False
    if not strong:
        return " " not in v and tokenish(v)
    if quoted:
        return len(v) >= 4 and v.count(" ") < 9
    if after[:1] in ("(", "[") or v.startswith(("/", "./", "~/", "--")) and not random_looking(v, 16):
        return False
    if re.fullmatch(r"[A-Za-z_]+", v):                        # a plain word: a value in a settings file, a variable in code
        return after[:1] not in (")", ",") and (name.isupper() or len(v) >= 8 and "_" not in v)
    return True


def find(text: str, key: str = "", ids: bool = False) -> list[tuple[int, int, str]]:
    """Every likely secret in the text as (from, to, kind), in order, not overlapping. `key` is the name the text stood under;
    `ids` says that this name is a known harmless one, such as a message id."""
    hits: list[tuple[int, int, str]] = []

    def add(a: int, b: int, kind: str) -> None:
        while b > a and text[b - 1] in ".,;:!?)" and kind not in ("private key", "cookies"):
            b -= 1
        if b > a:
            hits.append((a, b, kind))

    strength = secret_name(key) if key and not ids else ""
    if strength and 3 < len(text) < 5000 and "\n" not in text and worth(text, strength == "strong", True, name=key) \
            and (" " not in text or strength == "strong" and text.count(" ") < 6):
        return [(0, len(text), f"value of {strength_label(key)}")]
    for a, b, _ in key_blocks(text) if "PRIVATE KEY" in text or "PuTTY" in text else ():
        add(a, b, "private key")
    for kind, needles, pattern in FORMATS:
        if any(n in text for n in needles):
            for m in pattern.finditer(text):
                g = 1 if pattern.groups else 0
                if m[g] and not dull(m[g]) and (kind != "service token" or tokenish(m[g]) or changes(m[g]) >= 0.3 and re.search(r"[a-z][A-Z]", m[g])):
                    add(*m.span(g), kind)
    if ids:
        return merge(hits)

    def named(pattern, kind: str) -> None:
        for m in pattern.finditer(text):
            d = m.groupdict()
            part = "quoted" if d.get("quoted") else "bare"
            v, name = d[part], d.get("name") or ""
            if HARMLESS_TAIL.match(d.get("tail") or ""):
                continue
            strong = bool(d.get("strong")) if "strong" in d else secret_name(name) == "strong" if name else True
            if pattern is DEFAULT and not secret_name(name) and random_or_hex(v):
                add(*m.span(part), kind)
            if pattern in (NAMED_ENTRY, TABLE, DEFAULT) and not (secret_name(name) or SECRET_ENV.search(name)):
                continue
            if pattern is FLAG and not secret_name(name) and secret_name(re.sub(r"[-_][a-z]+$", "", name)) \
                    or pattern is TABLE and not re.search(r"\d", v):
                continue
            if worth(v, strong, part == "quoted", text[m.end():m.end() + 1], name + (d.get("tail") or "")):
                add(*m.span(part), kind)

    named(ASSIGN, "value next to a secret name")
    named(NAMED_ENTRY, "value next to a secret name")
    named(TABLE, "value next to a secret name")
    named(DEFAULT, "value next to a secret name")
    if "-" in text:
        named(FLAG, "secret in a command")
    for m in ENV_LINE.finditer(text):
        if SECRET_ENV.search(m["name"]) and not HARMLESS_TAIL.match(re.sub(r"^.*(?:PASSWORD|PASS|SECRET|TOKEN|KEY|AUTH|CREDENTIAL)", "", m["name"])) \
                and worth(m["bare"], secret_name(m["name"]) == "strong", False, "", m["name"]):
            add(*m.span("bare"), "environment variable")
    for m in PROSE.finditer(text):
        part = "quoted" if m["quoted"] else "bare"
        v = m[part].rstrip(".,;:!?)")
        weak = m["strong"].lower() in ("token", "key", "login", "secret", "cred", "creds", "credential", "credentials")
        mixed = re.search(r"\d", v) and re.search(r"[A-Za-z]", v) or re.search(r"\w[!@#$%^&*+?]+\w|\w[!#$%^*?]$", m[part])
        if m["strong"].lower() != "pin" and re.fullmatch(r"[0-9a-f]{7,12}|[0-9a-f]{40}|[A-Z]{2,8}-\d+", v) and "password" not in m[0].lower():
            continue                                            # a commit id, the short name of something in a cache, a ticket
        if m["strong"].lower() == "pin" and re.fullmatch(r"\d{4,8}", v):
            add(*m.span(part), "PIN in a sentence")
        elif len(v) >= 6 and not dull(v) and not re.search(r"^\W|://|^[\d.,:/%-]+$|[()]", v) and \
                (tokenish(v) and not re.search(r"[/=:]", v) if weak else mixed or part == "quoted"):
            add(*m.span(part), "password in a sentence")
    for m in AS_PASSWORD.finditer(text):
        if re.search(r"\d", m["bare"]) and re.search(r"[A-Za-z]", m["bare"]) and not dull(m["bare"]) and not re.search(r"[/=]", m["bare"]):
            add(*m.span("bare"), "password in a sentence")
    for m in CODE_LIST.finditer(text):
        codes = m[0].split("\n")
        if sum(bool(re.search(r"\d", c)) for c in codes) * 2 > len(codes) and len({c.split("-")[0] for c in codes}) * 2 > len(codes):
            for c in re.finditer(r"[a-z0-9]{4,6}-[a-z0-9]{4,6}", m[0]):
                add(m.start() + c.start(), m.start() + c.end(), "recovery code")
    for m in FOREIGN.finditer(text):
        if re.search(r"\d", m[1]) and re.search(r"[A-Za-z]", m[1]) and not dull(m[1]):
            add(*m.span(1), "password in a sentence")
    for m in QUOTED_WORDS.finditer(text):
        if not dull(m[2]):
            add(*m.span(2), "password in a sentence")
    for m in BARE_PAIR.finditer(text):
        if typed_password(m[1].rstrip(".,;:?)")) and re.search(r"[!#$%&*?@^]", m[1]) and not re.search(r"\*\*|\^", m[1]):
            add(*m.span(1), "password in a sentence")
    for m in CSV_HEAD.finditer(text) if re.search(r"[,;\t]", text) else ():
        for a, b in csv_column(text, *m.span()):
            add(a, b, "column of secrets in a table")
    for m in WORDS.finditer(text):
        add(*m.span(1), "password in a sentence")
    for m in TYPED.finditer(text):
        if typed_password(m[1]):
            add(*m.span(1), "password typed as a command")
    if key in ("command", "content", "text") and typed_password(text):
        add(0, len(text), "password typed as a command")
    for m in CODES.finditer(text):
        codes = list(re.finditer(r"[a-z0-9]{4,}(?:[- ][a-z0-9]{4,})*", m[1], re.I))
        if sum(bool(re.search(r"\d", c[0])) for c in codes) * 2 > len(codes):
            for c in codes:
                add(m.start(1) + c.start(), m.start(1) + c.end(), "recovery code")
    for m in PAIR.finditer(text):
        if re.search(r"\d", m[1]) and re.search(r"[A-Za-z]", m[1]) and not dull(m[1]):
            add(*m.span(1), "password in a sentence")
    lower = text.lower()
    if "authorization" in lower:
        named(HEADER, "login header")
    if "bearer" in lower or "basic" in lower:
        for m in BEARER.finditer(text):
            if not dull(m[1]) and (tokenish(m[1]) or random_looking(m[1], 12)):
                add(*m.span(1), "login header")
    if "cookie" in lower:
        for m in COOKIE.finditer(text):
            if re.search(r"=(?![<$%{])[^;\s]{8,}", m[1]):
                add(*m.span(1), "cookies")
    if "x-" in lower:
        for m in CUSTOM_HEADER.finditer(text):
            if not dull(m[1]) and (tokenish(m[1]) or len(m[1]) >= 16):
                add(*m.span(1), "login header")
    if "://" in text:
        for m in URL_LOGIN.finditer(text):
            if not dull(m["bare"]) or m["bare"] in ("secret", "changeme", "password", "admin", "root", "test"):
                add(*m.span("bare"), "password in an address")
        for m in URL_USER.finditer(text):
            if tokenish(m[1]):
                add(*m.span(1), "token in an address")
    if "=" in text and ("?" in text or "&" in text):
        for m in QUERY.finditer(text):
            if tokenish(m[1]) and not dull(m[1]):
                add(*m.span(1), "token in an address")
    for kind, needle, pattern in COMMANDS:
        if needle in text:
            for m in pattern.finditer(text):
                if not dull(m[1]) and (kind != ".pgpass line" or re.search(r"[A-Za-z]", m[1])):
                    add(*m.span(1), kind)
    for m in KEY_ALONE.finditer(text):
        if tokenish(m[1]) and not dull(m[1]):
            add(*m.span(1), "value next to a secret name")
    if re.search(r"seed|mnemonic|recovery|backup|wallet", lower):
        for m in SEED.finditer(text):
            add(*m.span(1), "wallet words")
    for m in LONE_WORDS.finditer(text):
        if m[1].count(" ") in (11, 14, 17, 20, 23) and len(set(m[1].split())) >= 11 and not re.search(r"\b(?:the|and|for|with|that|this|are|was)\b", m[1]):
            add(*m.span(1), "wallet words")
    for m in HEX_KEY.finditer(text):
        add(*m.span(1), "value next to a secret name")
    public = [m.span() for m in PUBLIC_BLOCK.finditer(text)] if "-----BEGIN" in text else []
    for m in LONG.finditer(text):
        name = re.match(r"[A-Za-z_]\w*=(?=\w)", m[0])                                # NAME=value: only the value
        start = m.start() + (name.end() if name and not random_looking(name[0][:-1], 12) else 0)
        v = text[start:m.end()]
        if not 20 <= len(v) <= 400 or any(a <= m.start() < b for a, b in public) or SUMS.search(text[max(0, start - 20):start]) \
                or re.match(r"(?i)sha\d{1,3}-", v) or PUBLIC.search(v):
            continue
        if hidden := inside(v):
            if hidden == "secret":
                add(start, m.end(), "secret in base64")
        elif random_looking(v.strip("=-_/")):
            add(start, m.end(), "random-looking text")
    return merge(hits)


def csv_column(text: str, a: int, b: int):
    """Where the values stand in the rows under a heading such as `id,login,password`."""
    head = text[a:b]
    sep = max(",;\t", key=head.count)
    names = [n.strip().strip('"').lower() for n in head.split(sep)]
    which = [i for i, n in enumerate(names) if re.fullmatch(r"(?:[\w -]*[_ -])?(?:password|passwd|pwd|pass|secret|token|api_?key)", n)]
    if len(names) < 2 or not which:
        return
    at = b + 1
    for row in text[b + 1:b + 200_000].split("\n"):
        cells = row.split(sep)
        if len(cells) != len(names):
            return
        for i in which:
            start = at + sum(len(c) + 1 for c in cells[:i])
            if len(cells[i].strip()) > 3 and not dull(cells[i].strip()):
                yield start, start + len(cells[i].rstrip())
        at += len(row) + 1


def random_or_hex(v: str) -> bool:
    return random_looking(v) or bool(re.fullmatch(r"[0-9a-f]{32,128}", v) and len(set(v)) > 8)


def typed_password(v: str) -> bool:
    """One word that no program is called: letters, a digit, and a capital or a sign that names do not have."""
    return bool(re.fullmatch(r"[^\s/\\]{8,64}", v) and re.search(r"\d", v) and re.search(r"[a-z]", v) and re.search(r"[A-Z]|[!#%^&*?@$]", v)
                and not re.search(r"[=<>|()]|^\W|\.\w{1,5}$", v) and not dull(v) and not IDS.match(v))


def strength_label(key: str) -> str:
    return re.sub(r"[^\w.-]", "", key)[:40] or "a secret name"


def inside(v: str) -> str:
    """"text" if v is base64 for ordinary text, "secret" if that text has a secret in it, "" if it is not such base64."""
    if not BASE64.fullmatch(v):
        return ""
    try:
        text = base64.b64decode(v.rstrip("=").replace("-", "+").replace("_", "/") + "=" * (-len(v.rstrip("=")) % 4)).decode("utf-8")
    except ValueError:
        return ""
    if not text or sum(c.isprintable() or c in "\n\t\r" for c in text) < len(text):
        return ""
    login = re.fullmatch(r"[\w.@+-]{2,64}:(?!//)\S*[\d!#$%&*.-]\S*\s?", text) and not re.search(r"\d:\d", text)
    return "secret" if login or len(text) < 4000 and find(text) else "text"


def merge(hits: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    for a, b, kind in sorted(hits, key=lambda h: (h[0], -h[1])):
        if out and a < out[-1][1]:
            if b > out[-1][1]:
                out[-1] = (out[-1][0], b, out[-1][2])
        else:
            out.append((a, b, kind))
    return out


# -- the log -----------------------------------------------------------------------------------------------------------------

# In a Claude Code log these hold ids and the like. Only the unmistakable token formats are looked for in them.
ID_KEYS = {"uuid", "parentUuid", "sessionId", "requestId", "id", "tool_use_id", "signature", "leafUuid", "promptId", "messageId", "agentId",
           "sourceToolAssistantUUID", "version", "gitBranch", "cwd", "timestamp", "type", "slug", "model", "role", "userType", "toolUseID", "parentToolUseID"}


UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")


def spreads(v: str) -> bool:
    """Whether to remove this value everywhere else as well. A password that is an ordinary word would take half the log with it."""
    if UUID.fullmatch(v):
        return False                                # far more often the id of something than a key
    return len(v) >= 7 and any(c.isdigit() for c in v) and any(not c.isdigit() for c in v) or len(v) >= 12 and changes(v) > 0.3 and not v.islower()


class Cleaner:
    """Feed it the log in order, in whole lines. `form` is "jsonl" or "text"."""

    def __init__(self, form: str, known: tuple[str, ...] = ()):
        if form not in ("jsonl", "text"):
            raise ValueError("the form of a log is jsonl or text")
        self.form, self.line, self.in_key = form, 0, False
        self.numbers: dict[str, int] = {}           # every value found so far
        self.everywhere: dict[str, str] = {}        # what to look for in all later text: value -> its kind
        self.pattern = None
        for v in known:
            self.learn(v, "a value you named")

    def learn(self, value: str, kind: str) -> int:
        number = self.numbers.setdefault(value, len(self.numbers) + 1)
        if spreads(value) and value not in self.everywhere:
            for form in {value, quote(value, safe=""), json.dumps(value)[1:-1]}:
                self.everywhere[form] = kind
                self.numbers.setdefault(form, number)
            self.pattern = None
        return number

    def feed(self, lines: list[str]) -> tuple[list[str], list[Removed]]:
        """The lines without the secrets, and what was removed. Values found late in these lines are removed from the early
        ones too; lines fed earlier are out of reach."""
        if self.form == "text":
            drafts = self.text(lines)
        else:
            drafts = [self.json_line(line) for line in lines]
        out, removed = [], []
        for n, (draft, found) in enumerate(drafts, self.line + 1):
            out.append(self.sweep(draft, found))
            removed += [Removed(n, kind, len(value), self.numbers[value]) for value, kind in found]
        self.line += len(lines)
        return out, removed

    # A draft is a line whose own secrets are already out: a str, or the parsed JSON value.

    def cut(self, text: str, hits, found: list) -> str:
        parts, at = [], 0
        for a, b, kind in hits:
            value = text[a:b]
            parts += [text[at:a], f"[removed: {kind} #{self.learn(value, kind)}]"]
            found.append((value, kind))
            at = b
        return "".join(parts) + text[at:] if parts else text

    def text(self, lines: list[str]):
        """Plain text is looked at as a whole, because names and values can stand on different lines."""
        found_at, text, starts = [], "".join(lines), [0]
        for line in lines:
            starts.append(starts[-1] + len(line))
        hits, open_now = find(text), False
        if self.in_key:                             # the last piece ended inside a private key
            end, stop, open_now = KEY_END.search(text), 0, False
            for line in lines:
                if (end and stop >= end.start()) or not KEY_LINE.match(line):
                    break
                stop += len(line)
            else:
                open_now = True
            stop = min(stop, end.start()) if end else stop
            hits = merge(hits + ([(0, stop, "private key")] if stop else []))
        blocks = key_blocks(text)
        self.in_key = open_now or bool(blocks and blocks[-1][2])
        drafts, h = [], 0
        for i, line in enumerate(lines):            # a hit over several lines is cut on each of them, so that line numbers stay
            found, mine = [], []
            while h < len(hits) and hits[h][1] <= starts[i]:
                h += 1
            for a, b, kind in hits[h:]:
                if a >= starts[i + 1]:
                    break
                a, b = max(a - starts[i], 0), min(b - starts[i], len(line.rstrip("\r\n")))
                if a < b and line[a:b].strip():
                    mine.append((a, b, kind))
            drafts.append((self.cut(line, mine, found), found))
        return drafts

    def json_line(self, line: str):
        found: list = []
        try:
            thing = json.loads(line, object_pairs_hook=no_twins)
            if not isinstance(thing, (dict, list)):
                raise ValueError
            return Parsed(line, self.walk(thing, "", found)), found
        except (ValueError, RecursionError):        # not JSON after all: still cleaned, as text
            return self.cut(line, find(line), found), found

    def walk(self, thing, key: str, found: list):
        if isinstance(thing, str):
            if len(thing) > 2000 and key in ("data", "signature") and re.fullmatch(r"[A-Za-z0-9+/=_-]+", thing):
                return thing                        # an image or the like
            return self.cut(thing, find(thing, key, key in ID_KEYS), found)
        if isinstance(thing, list):
            return [self.walk(v, key, found) for v in thing]
        if isinstance(thing, dict):
            name = next((thing[k] for k in ("name", "Name", "key", "Key") if isinstance(thing.get(k), str)), "")
            return {self.cut(k, find(k), found) if len(k) > 15 else k:
                    self.walk(v, name if k in ("value", "Value") and secret_name(name) else k, found) for k, v in thing.items()}
        if type(thing) is int and secret_name(key) == "strong" and thing > 999:
            return self.cut(str(thing), [(0, len(str(thing)), f"value of {strength_label(key)}")], found)
        return thing

    def sweep(self, draft, found: list) -> str:
        """Take out every value known by now."""
        if self.pattern is None and self.everywhere:
            self.pattern = re.compile("|".join(re.escape(v) for v in sorted(self.everywhere, key=len, reverse=True)))

        def again(m):
            found.append((m[0], self.everywhere[m[0]]))
            return f"[removed: {self.everywhere[m[0]]} #{self.numbers[m[0]]}]"

        def deep(thing):
            if isinstance(thing, str):
                return self.pattern.sub(again, thing) if self.pattern else thing
            if isinstance(thing, list):
                return [deep(v) for v in thing]
            if isinstance(thing, dict):
                return {deep(k): deep(v) for k, v in thing.items()}
            return thing
        if isinstance(draft, str):
            return deep(draft)
        thing = deep(draft.thing)
        if not found:
            return draft.line
        return json.dumps(thing, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass").decode("utf-8", "replace") + draft.end


class Parsed:
    def __init__(self, line: str, thing):
        self.line, self.thing, self.end = line, thing, line[len(line.rstrip("\r\n")):]


def no_twins(pairs):
    """Two values under one name: the parser would hide the first. Such a line is cleaned as text instead."""
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("the same name twice")
    return dict(pairs)


def summary(removed: list[Removed] | list[dict]) -> str:
    """What was removed, in words, without any of it."""
    rows = [r if isinstance(r, dict) else r.as_dict() for r in removed]
    if not rows:
        return "No likely secrets were found."
    kinds = Counter(r["kind"] for r in rows)
    values = len({r["number"] for r in rows})
    lines = [f"Removed {len(rows)} time{'s' * (len(rows) != 1)}, {values} different value{'s' * (values != 1)}:"]
    for kind, n in kinds.most_common():
        where = sorted({r["line"] for r in rows if r["kind"] == kind})
        lines.append(f"  {n:>4}  {kind}  (log line {', '.join(map(str, where[:8]))}{' and more' if len(where) > 8 else ''})")
    return "\n".join(lines)
