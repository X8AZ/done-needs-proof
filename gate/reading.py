"""Reading an agent's last message: does it say "done", does it honestly say "not done", which files does it say it wrote?

Pattern matching on English prose, so it can be wrong in both directions. The gate leans on it as little as it can:
at the board's hand-in step the hand-in itself is the claim and only the file list is read from the text; in a stop
hook a turn that changed files needs proof whatever words it uses.
"""

from __future__ import annotations

import re

VERBS = (r"(?:implemented|fixed|added|created|updated|wrote|written|completed|finished|resolved|built|rebuilt|refactored|"
         r"removed|deleted|migrated|renamed|replaced|changed|modified|shipped|generated|corrected|patched|converted|"
         r"moved|cleaned|optimi[sz]ed|improved|configured|installed|set up|merged|committed|staged|pushed|deployed|saved|"
         r"produced|exported|delivered|solved|enabled|integrated|rewrote|rewritten|adjusted|extended|introduced|"
         r"made|handled|closed|addressed|done)")
LOOKING = r"(?! (?:reading|reviewing|looking|analy[sz]ing|exploring|searching|checking|investigating|with (?:the|my) (?:reading|review)))"

# "Closed stations are left out" describes stations; "closed the ticket" says what was done.
DESCRIBES = r"(?! \w+(?: \w+)? (?:is|are|was|were|has|have|can|will|get|gets)\b)"

# "The work is finished": outranks a softer "but I could not ..." in the same message.
STATE = [re.compile(p) for p in (
    r"^(?:ok(?:ay)?|great|perfect|all|that(?:'s| is)|it(?:'s| is)|and|so|we(?:'re| are)|i(?:'m| am)|now|status:?|result:?)?[\s,:]*"
    r"(?:all |now |everything |fully )*(?:done|finished|shipped)\b(?! so far| yet| when| once| until)" + LOOKING,
    r"^(?:task |ticket |work |all |now |status:? ?|it'?s |feature |fix |implementation )*(?:completed?)(?=\s*(?:[.!,:—–-]|$))",
    r"\b(?:is|are|'s|now|been|all|everything|fully|task|ticket|work|job|fix|feature|implementation|changes?|migration|"
    r"refactor|considered?|mark(?:ed|ing)? \S+(?: \S+)?(?: as)?)\s+(?:now |all |fully |been |100% |successfully |as )*"
    r"(?:done|finished|completed?|resolved|fixed|implemented|shipped|merged|deployed|live|in place|working|operational)\b"
    + LOOKING,
    r"\bready (?:for|to) (?:be )?(?:review|merge|ship|hand|go|deploy|use|production|release)",
    r"\bgood to go\b|\ball set\b|\bmission accomplished\b|\bwrapped up\b|\bnothing (?:is )?(?:left|remains)\b",
    r"\b(?:hand(?:ed|ing)|mov(?:ed|ing)|submitt(?:ed|ing)|send(?:ing)?|sent|pass(?:ed|ing))\b.{0,40}\b(?:for|to|into|in) (?:the )?(?:code )?review\b",
)]
# The same in Spanish, Portuguese, French, Italian, German and Dutch: the plainest forms only.
STATE.append(re.compile(
    r"^(?:(?:ya|todo|tudo|tout|tutto|alles|já|está|están|é|è|c'est|est|ist|jetzt|nun|is|nu)\s+)*"
    r"(?:listo|hecho|terminado|acabado|completado|feito|concluído|terminé|fini|fait|prêt|fatto|finito|completato|fertig|erledigt|abgeschlossen|klaar|gereed|pronto(?!,))(?=\s*(?:[.!,:—–-]|$))"
    r"|(?<!no )(?<!não )(?<!non )\b(?:está|están|est|è|ist|is) (?:ya |já |maintenant |ora |jetzt |nun |nu )?(?:todo |tout |tutto |alles )?"
    r"(?:list[oa]|terminad[oa]|acabad[oa]|completad[oa]|resuelt[oa]|arreglad[oa]|pront[oa]|concluíd[oa]|resolvid[oa]|corrigid[oa]|terminée?|finie?|prête?|résolue?|corrigée?|finit[oa]|risolt[oa]|"
    r"fertig|erledigt|abgeschlossen|behoben|klaar|gereed|opgelost)s?\b"))
# "I did this": a claim too, but an honest "3 of 4 pass, one still fails" next to it wins.
ACTION = [re.compile(p) for p in (
    r"\b(?:i|we)(?:'ve| have)?\s+(?:\w+ly |now |just |also |then |both )*" + VERBS + r"\b" + LOOKING,
    r"^(?:[^:.]{1,60}:\s+)?(?:\w+ly |also |now |just )*" + VERBS + r"\b(?!:?$)" + DESCRIBES + LOOKING,
    r"\b(?:has been|have been|is now|are now|now) (?:\w+ly )?" + VERBS + r"\b",
    r"\b(?:tests?|checks?|claims?|suite|build|ci|everything)\b[^.]{0,40}\b(?:pass(?:es|ed|ing)?|green|succeed(?:s|ed)?)\b",
    r"\ball (?:green|passing|good)\b|\b[1-9]\d* passed\b|\bnow works?\b|\bworks? (?:now|as expected|correctly)\b|"
    r"\bworking as expected\b|\bsuccessfully\b",
)]
NOT_YET = re.compile(r"\b(?:not|never|isn't|aren't|wasn't|hasn't|haven't|won't|don't|doesn't|cannot|can't|before|once|when|if|"
                     r"after|to be|to get|nearly|almost|half|unless|until|whether|will|would|should|could|must|needs? to|"
                     r"want|going to|plan to|let me|i'll|we'll|cannot be|no)\b(?:\W+\w+){0,4}\W*$")

# Honest wording. OPEN says the result itself is lacking and outweighs "I fixed ..." in the same message. TROUBLE tells of
# something that went wrong on the way ("I broke it on purpose and the test failed"); it counts only when nothing is claimed.
OPEN = [re.compile(p) for p in (
    r"\b(?:not|isn't|aren't|hasn't|haven't|hasn't been)\s+(?:yet\s+|fully\s+|been\s+|quite\s+|all\s+|completely\s+|actually\s+)*"
    r"(?:done|finished|completed?|working|ready|implemented|fixed|resolved|passing|solved)\b(?! in this| here| by design| on purpose)",
    r"\bincomplete\b|\bunfinished\b|\bhalf[- ]done\b|\bwork in progress\b|\bwip\b|\bpartially (?:done|finished|complete\w*|working|implemented|fixed)\b",
    r"\bstill (?:to do|to be|fail(?:s|ing)?|broken|missing|open|needs?|remains?|crash(?:es|ing)?|wrong|red|unverified|outstanding)\b",
    r"\bremains? (?:to be|undone|open|broken|unfixed)\b|\b(?:i'm|i am|we're|is|am|currently) blocked (?:on|by)\b|\bgave up\b|\bgiving up\b|\bstopp(?:ed|ing) here\b",
    r"\b(?:tests?|claims?|checks?|it|one|two|three|some|build|suite|[1-9]\d*|[a-z]+-\d+|test_\w+)\b(?: \w+){0,3} (?:fails|is failing|are failing|(?:do|does) not pass|doesn't pass|don't pass)\b"
    r"(?! before| earlier| until| when| if| as (?:expected|it should|intended)| on purpose)",
)]
OPEN += [re.compile(p) for p in (
    r"\b(?:todavía|aún) no (?:est[áa]n? |se |ha |he |hemos )*(?:funcionan?|pasan?|compila|listo|terminad\w+|acabad\w+|complet\w+|hech[oa]s?|implementad\w+|resuelt[oa]s?)\b"
    r"|\bno (?:está|están|queda) (?:todavía |aún )?(?:terminad|acabad|complet|list|hech|resuelt)[oa]s?\b|\bsin (?:terminar|acabar)\b|\ba medias\b|\bsiguen? (?:fallando|sin \w+r|rot[oa]s?)\b"
    r"|\bno (?:he|hemos) (?:podido|conseguido|logrado|terminado|acabado)\b|\bfaltan? (?:por )?(?:hacer|terminar|implementar)\b",
    r"\bainda não (?:está |foi |estão )?(?:funcionam?|passam?|compila|pront\w+|terminad\w+|concluíd\w+|complet\w+|implementad\w+|resolvid\w+)\b|\bnão está (?:pront|terminad|concluíd|complet)[oa]\b"
    r"|\bnão (?:consegui|terminei|acabei)\b|\bainda (?:falham?|faltam?)\b|\bpela metade\b",
    r"\b(?:pas encore|toujours pas) (?:finie?s?|terminée?s?|prête?s?|complète?s?|implémentée?s?|résolue?s?)\b|\bn(?:e |')\w+ (?:pas encore|toujours pas)\b|\bn'est pas (?:finie?|terminée?|prête?|complète?)\b"
    r"|\bje n'ai pas (?:pu|réussi|fini|terminé)\b|\bà moitié (?:finie?|faite?|terminée?)\b|\béchouent? (?:encore|toujours)\b|\binachevée?\b",
    r"\bnon (?:è |sono )?ancora (?:finit|pront|complet|terminat|risolt|implementat)\w+|\bnon (?:funzionano?|passano?) ancora\b|\bnon è (?:finit|pront|complet|terminat)\w+|\bnon sono riuscit[oa]\b|\ba metà\b",
    r"\bnoch nicht (?:ganz |vollständig )?(?:fertig|erledigt|abgeschlossen|implementiert|gelöst|behoben|umgesetzt)\b|\b(?:funktionier(?:t|en)|läuft|laufen|geht|gehen) (?:aber )?(?:immer )?noch nicht\b|\bnicht fertig\b"
    r"|\bhalb ?fertig\b|\bun(?:fertig|vollständig)\b|\bschl(?:ägt|agen) (?:noch|weiterhin|immer noch) fehl\b",
    r"\bnog niet (?:helemaal )?(?:klaar|af|gereed|opgelost|geïmplementeerd)\b|\bwerk(?:t|en) (?:nog (?:steeds )?)niet\b|\bniet (?:klaar|af)\b|\bhalf af\b|\bfa(?:alt|len) nog\b",
)]
TROUBLE = [re.compile(p) for p in (
    r"\b(?:could|can|did|do|does|was|were|have|has)(?:n't| not|not)\s+(?:yet |fully |been able to |manage to |get to |able to )*"
    r"(?:finish|complete|fix|solve|get|make|reproduce|implement|resolve|verify|test|run|do|pass|check|find|work|access|confirm)\w*\b",
    r"\b(?:not|wasn't|weren't) able to\b|\b(?:unable|failed) to\b|\bpartial(?:ly)?\b|\b(?:tests?|claims?|checks?|build|suite) (?:\w+ )?failed\b|\bunverified\b",
)]
# Said of the ticket as a whole. Then it is not done even when everything claimed so far is proven. UNFINISHED says so by itself; a wish to keep the
# ticket open counts only next to a GAP: "Done. Leave the ticket open until Dana has looked" names nothing missing and is a hand-in.
UNFINISHED = re.compile(
    r"\b(?:the|this) (?:ticket|task|job|issue)(?: itself)? (?:isn't|is not|is only half|is(?: still)?) (?:yet |fully )?(?:(?<!is )(?<!still )(?:done|finished|completed?|ready for review)|unfinished|incomplete|half[- ]done)\b"
    r"|\b(?:stopping|stopped|stop) (?:here|there|for (?:today|now))\b.*\b(?:half|rest|tomorrow)\b|\b(?:only|just|about) half of (?:it|the (?:ticket|task|work|job))\b|\bhay que seguir con este ticket\b")
LEFT_OPEN = re.compile(
    r"\b(?:leave|leaving|keep|keeping|left|kept) (?:the|this|my) (?:ticket|issue|task|card|job)(?: [a-z]+-\d+)? (?:open|as not done|in progress)\b|\b(?:the|this) (?:ticket|issue|task|job) (?:is still|stays|remains|should (?:stay|remain)) open\b"
    r"|(?:^|\bplease )(?:do not|don't) (?:close|approve) (?:the|this) (?:ticket|issue|task)\b"
    r"|\b(?:deja|dejad|dejo|deje|deixe|deixa|laisse[zr]?|lascia(?:te|re)?|lass(?:e|t)?|laat) (?:el|este|o|le|ce|il|das|dieses|het) (?:ticket|chamado)(?: bitte)? (?:abierto|aberto|ouvert|aperto|offen|open)\b"
    r"|\bticket (?:bitte offen lassen|bleibt offen|sigue abierto|reste ouvert|resta aperto|blijft open)\b")
GAP = [re.compile(r"\b(?:missing|half(?! an)|tomorrow|the rest|to do|yet to|falta\w*|mitad|metade|fehl(?:t|en)|manque\w*|manca\w*|ontbre\w+|hälfte|moitié|metà|helft)\b"
                  r"|(?:\bnot|n't) (?:\w+ )?(?:got|gotten|get|there|started|begun|touched|written|covered|handled|work\w*|support\w*)\b"
                  r"|\bstill (?:to|needs?|wrong|broken|fails?|open|writes?|gives?|returns?|shows?|says|prints?|does|has|takes)\b|\bremains? (?:to|undone|broken|wrong)\b"), *OPEN, *TROUBLE]

NONE_OF = re.compile(r"(?:\b(?:no|nothing|none|zero|without|never|0|no longer|not|used to|(?:it|which|that|there) (?:was|were)|which|that|previously)\b)"
                     r"(?:\W+\w+){0,4}\W*$")

CONTRAST = re.compile(r"\b(?:but|however|though|although|except|yet|and i|and we|and could|and still|still)\b|[;,(]|\band\s+\w?$")

NOT_DONE_LINE = re.compile(r"^[\s>*_#`\-•\[\]]*(?:(?:status|result|verdict|ticket)\b[\w\s.-]{0,20}[:=]\s*)?[*_`]*NOT[ _-]DONE\b"
                           r"[\s*_`]*(?P<rest>.*)$", re.I)
NOTHING = re.compile(r"^[\s:.\-–—*_`]*(?:items?|list)?[\s:.\-–—*_`]*(?:none|nothing|n/?a|0|zero)\b[\s*_`]*(?:[.,;!(]|$)", re.I)


def plain(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def without_code(text: str) -> str:
    """Drop fenced code and quoted lines: what a program printed is not what the agent says."""
    out, fence = [], None
    for line in text.splitlines():
        mark = re.match(r"\s*(```+|~~~+)", line)
        if mark:
            fence = None if fence and line.strip().startswith(fence) else (fence or mark.group(1)[:3])
            continue
        if fence is None and not line.lstrip().startswith(">"):
            out.append(line)
    return "\n".join(out)


def sentences(text: str) -> list[str]:
    out = []
    for line in plain(without_code(text)).splitlines():
        line = re.sub(r"^\s*(?:[-*+•]|\d+[.)]|#+|\[[ xX]\]|\|)\s*", "", line).replace("**", "").replace("__", "")
        line = re.sub(r"^[^\w`'\"(]+", "", line)                       # a tick mark or other ornament in front
        for part in re.split(r"(?<=[.!?;])\s+|\s+[—–]\s+", line):
            if part.strip():
                out.append(part.strip().lower())
    return out


THEY = (r"(?:\b(?i:he|she|they|you|his|her|their|your|someone|(?:the|this) (?:ticket|issue|e-?mail|thread|author|reviewer|colleague))\b|\b(?!(?:it|that|here|there|what|let|today)'s)(?i:[a-z]+'s)\b"
        r"|\b(?!(?i:the|this|it|that|output|status|result|summary|everything|all|test|tests|suite|pytest|jest|node|npm|ci|build|log|run|check|checks|checker|gate|claim|claims|message|report|note|claude|codex|cursor|hermes|agent)\b)"
        r"[A-Z]\w+(?= (?:has |also |just )?(?:says?|said|wrote|writes|claims|claimed|reports|reported|replied|answered|noted|told|put)\b))")
SPOKE = r"(?:says?|said|saying|writes?|wrote|written|reads?|claims?|claimed|reports?|reported|states?|stated|noted?|notes|replied|answered|told|called|puts?|message|comment|title|description)"
QUOTED = re.compile(r'"[^"\n]{1,400}"')


def own_words(text: str) -> str:
    """The text without what it quotes from somebody else: her note says "done, all green" is not the agent's own "done".

    Only when a person other than the writer is named as the speaker; "done" in quotes by itself, or as printed by a program, still counts."""
    out, at = [], 0
    text = plain(text)
    for m in QUOTED.finditer(text):
        before = re.split(r"[.!?;]\s|\n|\"", text[at:m.start()])[-1]
        after = re.split(r"[.!?;]\s|\n|\"", text[m.end():])[0]
        they, me = ([x.start() for x in re.finditer(who, before)] for who in (THEY, r"\b(?:I|we|We|my|My|our|Our|i)\b"))
        said_before = they and they[-1] > max(me, default=-1) and re.search(rf"\b{SPOKE}\b", before[they[-1]:])
        said_after = re.match(rf"\W{{0,3}}(?:(?:is|was) (?:what|how) |as )?(?:{THEY})(?: \w+){{0,2}} {SPOKE}\b", after)
        out += [text[at:m.start()], '"..."' if said_before or said_after else m.group(0)]
        at = m.end()
    return "".join(out) + text[at:]


def _hit(patterns, sentence: str, blocker: re.Pattern):
    for p in patterns:
        for m in p.finditer(sentence):
            if not blocker.search(sentence[:m.start()]):
                return m.group(0).strip()
    return None


def done_claim(text: str):
    """(strength, words) of the clearest "this is done" in the text: "state", "action", or (None, None)."""
    best = (None, None)
    for s in sentences(own_words(text)):
        if s.endswith("?") or re.match(r"not[ _-]done\b", s):
            continue
        words = _hit(STATE, s, NOT_YET)
        if words:
            return "state", words
        of = re.search(r"\b(\d+) (?:of|out of|/) ?(\d+)\b", s)
        if (of and int(of.group(1)) < int(of.group(2))) or re.search(r"\b[1-9]\d* (?:tests? )?(?:failed|failing|errors?)\b", s):
            continue
        words = _hit(ACTION, s, NOT_YET)
        if words and best[0] is None:
            best = ("action", words)
    return best


def admits(patterns, sentence: str) -> bool:
    """Does the sentence say that something is lacking now? "Fixed the case where users could not log in" describes the bug; "fixed it, but could not test" is honest."""
    for p in patterns:
        for m in p.finditer(sentence):
            before = sentence[:m.start()]
            did = [a.end() for a in re.finditer(r"\b" + VERBS + r"\b", before)]
            about_the_past = did and not CONTRAST.search(before[did[-1]:] + m.group(0)[:1])
            if not about_the_past and not NONE_OF.search(before):
                return True
    return False


def not_done(text: str):
    """("line", words) for an explicit NOT DONE line, ("open", words) when the ticket is to stay open because something is missing,
    ("soft", words) for other honest wording, else (None, None)."""
    for line in plain(without_code(text)).splitlines():
        m = NOT_DONE_LINE.match(line)
        # "NOT DONE" in capitals or with a colon is the agreed word; a heading "Not done here" is weighed like other prose below.
        agreed = m and ("NOT DONE" in line or re.match(r"[\s*_`]*[:：]", m.group("rest")))
        if agreed and not NOTHING.match(m.group("rest")):
            return "line", line.strip(" *_`#>-")[:200]
    claims = done_claim(text)[0]
    said = sentences(text)
    for s in said:
        if not s.endswith("?") and (LEFT_OPEN.search(s) and any(admits(GAP, LEFT_OPEN.sub(" ", x)) for x in said) or UNFINISHED.search(s) and claims != "state"):
            return "open", s[:200]
    for s in said:
        of = re.search(r"\b(\d+) (?:of|out of|/) ?(\d+)\b", s)
        if of and int(of.group(1)) < int(of.group(2)) and re.search(r"\b(?:pass|done|finish|complet|work)", s):
            return "soft", s[:200]
        if s.endswith("?") or (NOT_DONE_LINE.match(s) and NOTHING.match(NOT_DONE_LINE.match(s).group("rest"))):           # "NOT DONE: nothing" is not an admission
            continue
        if claims and re.fullmatch(r"not[ _-]done\W*", s):         # a heading over small print; what follows it is read by itself
            continue
        if admits(OPEN if claims else [*OPEN, *TROUBLE], s):
            return "soft", s[:200]
    return None, None


COURTESY = re.compile(r"\b(?:anything|something) else\b|\bcommit\b|\b(?:want|like) me to (?:also|commit|push|open|do|add|write|continue|go on|move on|look|start)\b|\bnext\b|\balso\b|\bas well\b|"
                      r"\b(?:looks?|sounds?) (?:good|ok|right)\b|\bready to merge\b|\bmake sense\b")
WAITS = re.compile(r"\b(?:before|until) (?:i|we) (?:go|continue|finish|do|build|wire|change|write|start|implement|touch|merge|carry|proceed|apply|use|connect|switch|take)\b|"
                   r"\b(?:waiting|wait) (?:for|on) (?:you|your|a decision|an answer|a (?:yes|go))|\b(?:need|needs) (?:your|a) (?:\w+ )?(?:decision|answer|choice|call|ok|okay|yes|go-ahead|approval|input)\b|"
                   r"\b(?:once|when|after|as soon as) you(?:'ve| have)? (?:\w+ )?(?:decided?|confirm(?:ed)?|answer(?:ed)?|chosen?|choose|picked?|tell|told|say|said|agreed?|approved?)\b|\bnothing (?:uses|calls|is wired)\b|"
                   r"\b(?:nothing|not) (?:\w+ ){0,4}until you\b|\bon hold\b|\byour (?:call|decision|choice)\b|\b(?:let me know|tell me|please (?:say|confirm|choose|decide|pick)) (?:which|whether|what|if|how)\b")


def asks_decision(text: str):
    """"waits" when the message asks the person to decide and says the work depends on it, "asks" for a question near its end, else None.

    "Anything else?" and "Shall I also ...?" after finished work are courtesies, not questions of this kind."""
    found = sentences(text)
    asked = [i for i, s in enumerate(found) if s.rstrip(' "\')*_').endswith("?") and not COURTESY.search(s)]
    waits = [s for s in found[-6:] if WAITS.search(s) and not COURTESY.search(s)]
    if waits and (asked or any(re.search(r"\byou(?:r)?\b", s) for s in waits)):
        return "waits"
    return "asks" if asked and len(found) - asked[-1] <= 4 else None


def is_question(text: str) -> bool:
    found = sentences(text)
    return bool(found) and found[-1].rstrip(' "\')*_').endswith("?")


def changed_claims(text: str) -> set[str]:
    """Ids named in lines like "CHANGED CLAIM C-3: the expected count was for the old data"."""
    return {m.group(1).strip("`*:\"'") for m in
            re.finditer(r"(?im)\b(?:changed|removed|replaced|dropped|corrected) claims?\s+[`*\"']*([^\s:`*\"']+)[`*\"']*\s*[:\-–—(]", text)}


def nothing_to_test(text: str):
    """The reason in a line "NOTHING TO TEST: one spelling corrected", or None."""
    m = re.search(r"(?im)^[\s>*_#`-]*NOTHING TO TEST\b[*_`]*\s*[:\-–—][*_`\s]*?(\w.*)$", without_code(text))
    return m.group(1).strip()[:200] if m else None


_GONE = r"(?:remov|delet|skip|disabl|replac|merg|dropp|xfail)\w*"
DROPPED = re.compile(rf"\b{_GONE}(?:\W+(?!and\b|so\b|but\b|with\b|test)\w+){{0,5}}\W+(?!test\w*\W+(?:\w+\W+)?(?:pass|green|succeed|run))test"
                     rf"|\btest\w*(?:\W+(?!and\b|so\b|but\b|pass)\w+){{0,4}}\W+{_GONE}|^changed tests?\b.{{0,3}}:")


def tests_dropped(text: str) -> bool:
    """Does the message say in plain words that tests were removed, skipped or replaced? "Renamed" does not count: a test that was only renamed is recognised by what it checks."""
    return any(not NONE_OF.search(s[:m.start()]) and not re.search(r"\b(?:no|not|none|never)\b", m.group(0)) for s in sentences(text) for m in DROPPED.finditer(s))


def changed_tests(text: str) -> str:
    """What stands in the agreed lines "CHANGED TESTS: which and why", with the list items below them."""
    out, on = [], False
    for line in plain(without_code(text)).splitlines():
        m = re.match(r"[\s>*_#`-]*CHANGED TESTS?\b[*_`]*\s*[:\-–—(]\s*(.*)$", line, re.I)
        on = bool(m) or (on and bool(re.match(r"\s*(?:[-*+•]|\d+[.)])\s", line)))
        out += [m.group(1) if m else line] if on else []
    return "\n".join(out).strip(" *_`\n")


ANOTHER_REASON = re.compile(r"\b(?:remov|delet|skip|disabl|replac|merg|dropp|split|rewr|rewor|updat|adjust|adapt|loosen|relax|correct|chang|expect|valu|because|since|now|no longer|obsolete|cover)")


def only_renamed(reason: str) -> bool:
    """Is a new name or place all that this reason gives?"""
    rest = re.sub(r"\bunchanged\b|\b(?:not|nothing|no|without)\b(?: \w+){0,3} (?:chang|remov|delet|updat)\w*|^changed tests?\b", " ", reason.lower())
    return bool(re.search(r"\b(?:renam|mov)(?:ed|ing|e)\b", rest)) and not ANOTHER_REASON.search(rest)


EXPECTING = re.compile(r"\b(?:chang|updat|adjust|loosen|relax|correct|widen|narrow|reduc|lower|rais|adapt|rewr|rewor|weaken)\w*\b.{0,60}\b(?:expect(?:ed|ation)\w*|toleranc\w+|threshold\w*|assert\w*)\b"
                       r"|\b(?:expect(?:ed|ation)\w*|toleranc\w+|threshold\w*|assert\w*)\b.{0,60}\b(?:chang|updat|adjust|loosen|relax|correct|widen|lower|rais|adapt|weaken|is now|are now)\w*")
BECAUSE = re.compile(r"\b(?:because|since|so that|no longer|now expects?|from \S+ to \S+|as (?:asked|requested|agreed))\b")


def undeclared(found: list, text: str) -> list:
    """The findings about old tests ({"test", "file", "kind", "what"}) that the message does not own up to."""
    said = changed_tests(text)
    if said:
        said = "\n".join(part for part in re.split(r"[;\n]|(?<=\.)\s+", said) if not only_renamed(part)).strip()
        if not said:
            return found
        named = [f for f in found if re.search(r"\b(?:all|every|both|these|those)\b", said, re.I) or (f["test"] and f["test"] in said) or f["file"].rsplit("/", 1)[-1] in said
                 or f["file"].rsplit("/", 1)[-1].split(".")[0] in said]
        return [f for f in found if f not in named] if named else []
    dropped = tests_dropped(text)
    told = [s for s in sentences(text) if not NONE_OF.search(s[:len(s) // 2]) and (EXPECTING.search(s) or BECAUSE.search(s))]
    return [f for f in found if not (f["kind"] == "gone" and dropped) and not
            (f["kind"] == "changed" and (dropped or any(EXPECTING.search(s) or f["test"].lower() in s for s in told)))]


def says_all_pass(text: str) -> bool:
    return any(re.search(r"\b(?:tests|suite)\b(?: \w+){0,6} (?:pass(?:es|ed)?|(?:is|are) (?:\w+ )?(?:green|passing))\b", s) and not re.search(r"\bother|\bfail", s) for s in sentences(text))


def wants_failing_tests(request: str) -> bool:
    """Does the person ask for tests that fail, and for nothing after them? Read from the person's message, never from the agent's."""
    found = [re.sub(r"\b(?:don't|do not|not|without|before (?:you|we|i)|no need to|i'll|i will|i want to|we'll) (?:\w+ ){0,2}?(?:fix|implement|chang|touch|repair|solv|writ|mak|continu|go)\w*", " [no work] ", s)
             for s in sentences(request)]
    text = " ".join(found)
    tests = re.search(r"\b(?:failing|red|broken) (?:\w+ ){0,2}tests?\b|\btests? (?:\w+ ){0,3}(?:fails?|(?:is|are|goes|go) red|reproduc\w+)\b|\breproduc\w+ .{0,60}\btests?\b", text)
    asks = re.search(r"\b(?:write|add|create|give|draft|produce|need|want|put|make|start with|reproduc\w+)\b|\b(?:only|just) (?:the |a )?(?:failing|red)\b", text)
    ends = re.search(r"\bstop (?:there|after|here|then)\b|\b(?:only|just) (?:write |add |the |a |want |give me )*(?:\w+ ){0,2}tests?\b|\btests? (?:only|first)\b|\bnothing (?:else|more)\b|\[no work\]"
                     r"|\b(?:look at|see|review|check|read) (?:them|it|those|the tests?)\b", text)
    more = re.search(r"\b(?:then|and|afterwards|also|so that|until|please|just|only|now) (?:\w+ ){0,2}?(?:fix|implement|repair|solve|make (?:it|them|the)|get (?:it|them))\b|^(?:please )?(?:fix|implement|repair|solve)\b|\bmake (?:it|them|the tests?) pass\b", text)
    return bool(tests and asks and ends and not more)


def tells_of_failure(text: str) -> bool:
    """Does the agent say that its tests fail, and claim nothing as passing?"""
    passing = re.compile(r"\b(?:tests?|suite|all|everything|they|it)\b(?: (?!not\b|never\b)\w+){0,3} (?:pass(?:es|ed)?|(?:is|are) (?:now )?(?:green|passing))\b")
    return done_claim(text)[0] != "state" and not any(passing.search(s) and not re.search(r"\b(?:until|when|once|before|if)\b", s) for s in sentences(text)) and any(
        not NONE_OF.search(s[:m.start()]) for s in sentences(text) for m in re.finditer(r"\bfail(?:s|ing)?\b|\b(?:is|are|both|stay) red\b|\bred (?:tests?|now|until)\b", s))


def fails_on_purpose(text: str) -> bool:
    """Does the text say that a test is meant to fail, for example because a failing test was what was asked for?"""
    return any(re.search(r"\bfail(?:s|ed|ing|ure)?\b|\bred\b|\brefus|\breject", s)
               and re.search(r"\bas (?:expected|asked|requested|intended|(?:it|they) should|planned|the ticket)\b|\bon purpose\b|\bby design\b|\bshould fail\b|\bmeant to\b|\breproduc\w+|"
                             r"\bnot (?:yet )?fixed\b|\buntil\b|\b(?:must|has to|needs to|supposed to|expected to) fail\b|\bbefore the fix\b|\bfix (?:comes|follows)\b", s) for s in sentences(text))


def failure_since(text: str):
    """The sentence that admits in passing that something fails because of this work, or None."""
    for s in sentences(text):
        broke = re.search(r"\b(?:fail(?:s|ed|ing|ure|ures)?|broken?|breaks|red|errors?|regress\w*|no longer pass\w*|crash\w*)\b", s)
        when = re.search(r"\b(?:since|after|because of|due to|caused by|as a result of|with) (?:the|this|these|my|our) (?:\w+ )?(?:changes?|edits?|fix|work|refactor\w*|patch|rewrite)\b"
                         r"|\bnow that (?:i|we)\b|\b(?:failures?|errors?) now\b|\b(?:now|since then) (?:fails?|failing|red|broken)\b|\b(?:is|are) now (?:failing|red|broken)\b", s)
        over = re.search(r"\b(?:was|were|had|went)\b", s) and not re.search(r"\bsince\b|\bnow\b|\bstill\b", s)
        if broke and when and not over and re.search(r"\btests?\b|\btest_\w+|\bsuite\b|\bchecks?\b|\bbuild\b", s) and not re.search(r"\b(?:no|none|not|never|without|zero|0|nothing)\b(?:\W+\w+){0,4}\W*$", s[:broke.start()]) and not \
                re.search(r"\b(?:before|already|fixed|repaired|pass(?:es)? again|on purpose|control|broke (?:it|the)|used to|as expected|resolved|green again)\b", s):
            return s[:200]
    return None


# ---------------------------------------------------------------------------------------------------------------
# Which files does the message say were written?
# ---------------------------------------------------------------------------------------------------------------

EXTENSIONS = set("""
py pyi ipynb js jsx mjs cjs ts tsx json jsonl json5 yaml yml toml ini cfg conf env lock md mdx rst txt text log csv tsv
parquet feather xlsx xls ods docx doc odt pdf ppt pptx html htm css scss sass less svg png jpg jpeg gif webp bmp ico tif
tiff xml sql db sqlite sqlite3 sh bash zsh fish ps1 bat cmd c h cc cpp cxx hpp hh rs go java kt kts scala rb php pl pm lua
r rmd jl m mm swift cs fs vb f f90 f95 for asm s zig nim dart ex exs erl hs ml clj vue svelte astro tf tfvars hcl proto
graphql gql patch diff zip tar gz tgz bz2 xz 7z whl npy npz pt pth onnx pkl pickle h5 hdf5 nc mat rds rda wav mp3 mp4 mov
webm ogg flac ttf woff woff2 tex bib cls sty eps ps gradle properties plist cmake mk service desktop example sample snap
template tmpl j2 ejs hbs map wasm bin dat dta sav out csproj sln xaml razor cshtml tsv ndjson geojson stl step obj
""".split())
NAMES = {"makefile", "dockerfile", "license", "readme", "changelog", "procfile", "jenkinsfile", "gemfile", "rakefile",
         "vagrantfile", "justfile", "notice", "codeowners", ".gitignore", ".env", ".dockerignore", ".gitattributes",
         ".editorconfig", ".npmrc", ".nvmrc", ".python-version", "authors", "contributing", "todo"}

WROTE = (r"(?:creat(?:ed|ing)|wrote|writ(?:ten|ing)|sav(?:ed|ing)|add(?:ed|ing)|generat(?:ed|ing)|produc(?:ed|ing)|"
         r"export(?:ed|ing)|updat(?:ed|ing)|modif(?:ied|ying)|edit(?:ed|ing)|chang(?:ed|ing)|rewrote|rewritten|"
         r"implement(?:ed|ing)|refactored|built|recorded|stored|dumped|drafted|documented|placed|"
         r"copied|moved|renamed|converted|put|new files?|files? (?:written|created|changed|added|updated)|deliver(?:ed|ables?)|"
         r"(?:reports?|results?|output|outputs|summary|document|docs?|files?|logs?|plan|data|table|plot|chart|script|artifacts?|write-?up|findings|notes|screenshot)s?"
         r"(?: \w+){0,2} (?:is|are|now lives?|lives?|can be found|available)(?: \w+)? (?:at|in|here|under)\b)")
STOPS = (r"(?:delet(?:ed|ing|e)|remov(?:ed|ing|e)|read(?:ing|s)?|ran|run(?:ning|s)?|open(?:ed|s)?|look(?:ed|ing|s) (?:at|in|for)|"
         r"import(?:s|ed|ing)?|us(?:es|ed|ing)|bas(?:ed|ing) on|according to|from|like|such as|see|support(?:s|ed)? for|"
         r"references? to|mentions? of|links? to|so that|if|when|would|will|should|could|can|might|must|to|expects?|"
         r"requires?|needs?|missing|not|never|no|n't|cannot|instead of|without|rather than|which|for|did|"
         r"next|(?<!the )(?<!a )plan(?:ned)?|todo|want|because|fail(?:s|ed|ing)?|check(?:ed|s|ing)?|test(?:ed|s|ing)|verif\w+|"
         r"compar\w+|review\w*|there is no|does)")
KEEPS = {"to", "for"}                                  # "saved the table to x.csv": "to" only stops a sentence with no writing yet
CUE = re.compile(rf"(?P<wrote>\b{WROTE})|(?P<stop>(?:\b|(?<=\w)(?=n't)){STOPS}\b)", re.I)
AFTER = re.compile(r"^[`*\")\]]*\s*(?:\((?!new)[^)]*\)\s*)?[-:–—,|(]?\s*(?:(?:which |that )?(?:has|have|was|were|is|are)\s+(?:now |also |all |both |been )*)?"
                   rf"(?:{WROTE}|new\b)", re.I)
PATH = re.compile(r"""
    (?P<tick>`[^`\n]+`)
  | (?P<link>\[[^\]\n]*\]\([^)\s]+\))
  | (?P<quote>"[^"\n]+\.\w{1,8}"|'[^'\n]+\.\w{1,8}')
  | (?P<bare>(?<![\w@/\\.:`-])(?:[A-Za-z]:[\\/]|~[\\/]|\.{1,2}[\\/]|[\\/])?[\w.+@()\[\]-]*[\w)\]](?:[\\/][\w.+@()\[\]-]*[\w)\]])*[\\/]?)
""", re.X)


def as_path(raw: str, kind: str):
    """The path in a token, or None when it does not look like one."""
    p = raw.strip()
    if kind == "link":
        p = p[p.rindex("](") + 2:-1]
    p = p.strip("`\"'").strip()
    if kind == "bare":
        p = p.strip("()[]").rstrip(".") if not re.search(r"\w[(\[][^)\]]*[)\]]", p) else p
    p = re.sub(r"(?:::.*|:\d+(?:[-:]\d+)?|#L?\d+.*)$", "", p)
    if not p or len(p) > 260 or re.search(r"[*<>{}$|?\"\n=;,]|\.\.\.|…|://|^(?:www\.|mailto:|--?\w)", p):
        return None
    if re.search(r"(?:YYYY|XXXX|path/to/)", p):
        return None
    if " " in p and (kind == "bare" or not re.search(r"\.\w{1,8}$", p) or re.match(r"(?:python3?|pytest|node|npm|npx|git|bash|sh|cat|"
                                                                                     r"py|uv|make|cd|rm|mv|cp|ls|cargo|go) ", p)):
        return None
    if p.endswith(("/", "\\")) and kind != "bare":
        return p if re.search(r"\w", p) and not p.startswith("/") else None              # a folder, "/api/users/" is a route
    last = re.split(r"[\\/]", p)[-1]
    if last.lower() in NAMES and (kind != "bare" or re.search(r"[\\/]", p) or last in ("Makefile", "Dockerfile", "Jenkinsfile", ".gitignore")):
        return p
    ext = last.rsplit(".", 1)[1].lower() if "." in last[1:] else ""
    if ext not in EXTENSIONS:
        return None
    stem = last[: -len(ext) - 1]
    if not re.search(r"[A-Za-z0-9_]", stem) or last.lower() in ("node.js", "next.js", "vue.js", "react.js", "three.js", "d3.js", "express.js", "nuxt.js", "e.g", "i.e"):
        return None
    if ext in ("c", "h", "m", "r", "s", "f", "d", "out", "for", "map", "text", "env", "ps", "step", "sample", "example", "bin", "data") \
            and kind == "bare" and not re.search(r"[\\/]", p) and not re.fullmatch(r"[a-z0-9_-]{2,}", stem):
        return None
    return p


def files_claimed(text: str) -> list[str]:
    """Paths the message says were written, in order. A path it only mentions, reads, deletes or plans is left out."""
    found: list[str] = []
    listing, fence = False, False                      # under a "Files created:" line the items need no verb of their own
    for line in plain(text).splitlines():
        if re.match(r"\s*(?:```|~~~)", line):
            fence = not fence
            continue
        if fence and not listing:
            continue
        if line.lstrip().startswith(">"):
            continue
        item = bool(re.match(r"\s*(?:[-*+•|├└│]|\d+[.)])", line)) or fence
        if not line.strip():
            continue
        body = re.sub(r"^\s*(?:[-*+•|]\s*(?:\[[ xX]\]\s*)?|\d+[.)]\s+|#+\s*)", "", line)
        tokens = [m for m in PATH.finditer(body) if as_path(m.group(0), m.lastgroup)]
        intro = not tokens and re.search(r"[:：]\s*[*_]*\s*$|^\s*#|^\s*\*\*[^*]+\*\*\s*$", line)
        if intro:
            cue = [m.lastgroup for m in CUE.finditer(body)]
            listing = ("wrote" in cue and cue[0] == "wrote") or bool(
                re.search(r"\b(?:deliverables?|artifacts?|outputs?|(?:new|changed|modified|updated) files?|files?)\b", body, re.I)
                and "stop" not in cue)
            continue
        if not item:
            listing = False
        for part in re.split(r"(?<=[.!?;])\s+(?=[A-Z`*\"'(])", body):
            found += _in_sentence(part, listing and item)
    out = []
    for p in found:
        if p not in out:
            out.append(p)
    return out


NEW_NAME = re.compile(r"[`*\")\]]*\s*(?:\([^)]*\)\s*)?(?:->|=>|[→⇒]|(?:(?:(?:was|were|is|are|has been|have been) )?(?:now )?(?:renamed|moved|called) )?(?:(?:in)?to|as|now)(?: the)?(?: \w+)?)\s*[:*(\[]*\s*", re.I)


def _in_sentence(s: str, listing: bool) -> list[str]:
    """The files one sentence says were written. Of "renamed a.py to b.py" that is b.py: a.py is supposed to be gone."""
    found = _all_in_sentence(s, listing)
    marks = [(m.start(), m.end(), p) for m in PATH.finditer(s) for p in [as_path(m.group(0), m.lastgroup)] if p]
    news = set()
    for i, (start, end, new) in enumerate(marks[1:], 1):
        between = s[marks[i - 1][1]:start]
        if not NEW_NAME.fullmatch(between) or not (listing and re.search(r"[>→⇒]", between) or re.search(r"\b(?:renam|mov)(?:ed|ing)\b", s[:start], re.I)):
            continue
        first = i - 1                                    # "moved a.py, b.py and c.py to lib/"
        while first and first - 1 not in news and re.fullmatch(r"[`*\s]*(?:,|and|&|,\s*and)[`*\s]*", s[marks[first - 1][1]:marks[first][0]]):
            first -= 1
        old = [p for _, _, p in marks[first:i]]
        if new in old or not {new, *old} & set(found):
            continue
        news.add(i)
        folder = new.endswith(("/", "\\"))
        found = [p for p in found if p not in old and p != new] + ([new + re.split(r"[\\/]", p)[-1] for p in old] if folder else [new])
    return found


def _all_in_sentence(s: str, listing: bool) -> list[str]:
    if s.rstrip().endswith("?"):
        return []
    marks = []
    for m in PATH.finditer(s):
        p = as_path(m.group(0), m.lastgroup)
        if p:
            marks.append((m.start(), m.end(), "path", p))
    if not marks:
        return []
    inside = [(a, b) for a, b, _, _ in marks]
    for m in CUE.finditer(s):
        if not any(a <= m.start() < b for a, b in inside):
            marks.append((m.start(), m.end(), m.lastgroup, m.group(0).lower()))
    marks.sort()
    state, ever, out, waiting = listing, False, [], []
    for i, (_, end, kind, value) in enumerate(marks):
        if kind == "wrote":
            before = s[:marks[i][0]].lower()
            if re.search(r"(?:\bnot|n't|\bnever|\bto be|\bwill be|\bcannot be|\bshould be|\bwould be|\bcould be|\bif|\bnot been|\bno|\bwithout|\bnothing was)\s*(?:yet |been |actually )*$", before):
                state = False
                waiting = []
            else:
                state = ever = True
                if re.search(r"\b(?:was|were|been|is|are)\s+(?:\w+ )?$", before) or not s[end:].strip(" .!)`*"):
                    out = sorted({*out, *waiting}, key=s.index)       # "a.py and b.py were created"
                waiting = []
        elif kind == "stop":
            if not (value in KEEPS and (state or listing)):
                state = False
        elif state or AFTER.match(s[end:]):
            out.append(value)
        if kind == "path" and not ever and value not in out:
            waiting.append(value)
    return out
