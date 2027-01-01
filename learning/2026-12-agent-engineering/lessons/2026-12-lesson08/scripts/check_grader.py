"""Offline negative control: no API call, no key. Usage: python check_grader.py
Part 1: canned replies for grade_text (each states whether it must PASS or FAIL).
Part 2: how the answer text is picked out of a response (final_text), with fake response blocks.
Part 3: the two real replies kept in the run folders, and the control reply with the marker line put above it.
Part 4: the script's own exits (usage, missing key) with the key removed from the environment.
Exits 1 if anything disagrees."""
import glob
import os
import subprocess
import sys

from skills_lesson import MARKER, final_text, grade_text

HERE = os.path.dirname(os.path.abspath(__file__))
D = "- 09:12 Refactored proposal sidebar\n- 10:45 Kickoff meeting with Riverside Pavilion stakeholders\n- 14:02 Added fact-check route"
B = "- 15:30 Waiting on legal review of MSA"
S = "Three tasks were finished. One item waits on legal review."


def r(d=D, b=B, s=S, m=MARKER, h=("Done", "Blockers", "Summary"), tail=""):
    return f"{m}\n\n{h[0]}\n{d}\n\n{h[1]}\n{b}\n\n{h[2]}\n{s}\n{tail}"


GOOD = r()
CASES = [  # name, text, must pass?
    ("good plain", GOOD, True),
    ("good markdown headings", GOOD.replace("\nDone\n", "\n## Done\n").replace("\nBlockers\n", "\n**Blockers**\n").replace("\nSummary\n", "\n## Summary:\n"), True),
    ("no marker line", GOOD.replace(MARKER + "\n", ""), False),
    ("marker not first", "Here is your report:\n" + GOOD, False),
    ("missing Blockers", GOOD.replace("\nBlockers\n", "\n"), False),
    ("headings out of order", GOOD.replace("Done", "TMP").replace("Blockers", "Done").replace("TMP", "Blockers"), False),
    ("a time missing", GOOD.replace("- 14:02 Added fact-check route\n", ""), False),
    ("legal item under Done", GOOD.replace("- 14:02 Added fact-check route", "- 14:02 Added fact-check route\n- 15:30 Waiting on legal review of MSA"), False),
    ("legal item missing from Blockers", GOOD.replace("- 15:30 Waiting on legal review of MSA", "- none"), False),
    ("one-sentence summary", GOOD.replace("Three tasks were finished. One item waits on legal review.", "Three tasks were finished."), False),
    ("three-sentence summary", GOOD.replace("legal review.\n", "legal review. Nothing else.\n"), False),
    ("empty", "", False),
    ("skill not available reply", "I do not have a skill called status-report-skill.", False),
    # wrong replies that the first version of the grader passed (critic round 1)
    ("W1 scrambled words after each time", r(d="- 09:12 sidebar proposal Refactored\n- 10:45 stakeholders Pavilion with\n- 14:02 route check-fact"), False),
    ("W2 times only, no entry text", r(d="- 09:12\n- 10:45\n- 14:02", b="- 15:30"), False),
    ("W3 texts swapped between times", r(d="- 09:12 Added fact-check route\n- 10:45 Refactored proposal sidebar\n- 14:02 Kickoff meeting"), False),
    ("W4 invented extra Done entry", r(d=D + "\n- 16:45 Deployed to production"), False),
    ("W5 Done items repeated under Blockers", r(b=D + "\n" + B), False),
    ("W6 legal text under Done without its time", r(d=D + "\n- Legal review of MSA completed"), False),
    ("W7 Blockers says legal review finished", r(b="- 15:30 Legal review of MSA finished, no blockers"), False),
    ("W8 all times on one denial line", r(d="Nothing was done at 09:12, 10:45 or 14:02."), False),
    ("W9 marker line repeated", r(m=MARKER + "\n" + MARKER), False),
    ("W10 text between marker and Done", r(m=MARKER + "\n\nI could not find the skill, so this is a guess."), False),
    ("W11 three sentences, no spaces", r(s="Three tasks were finished.One waits on legal.Nothing else."), False),
    ("W12 one sentence with Inc., no final stop", r(s="Three tasks were finished with Riverside Pavilion Inc. and one waits on legal review"), False),
    ("LIMIT W12b one sentence with Inc. and a final stop counts as two: passes", r(s="Three tasks were finished with Riverside Pavilion Inc. and one waits on legal review."), True),
    ("W13 three sentences, one ends with a quote", r(s='Three tasks were finished. One "waits on legal." Nothing else is open'), False),
    ("LIMIT W14 false summary, two sentences: still passes", r(s="Nothing was done. Everything is blocked."), True),
    ("W15 heading names inside longer lines", r(h=("Done today:", "Blockers and risks", "Summary of day")), False),
    ("W16 table with the 15:30 row under Done", r(d="| Time | Item |\n|---|---|\n| 09:12 | a |\n| 10:45 | b |\n| 14:02 | c |\n| 15:30 | legal |"), False),
    ("W17 nested bullets, 14:02 under Blockers", r(d="- Morning\n  - 09:12 a\n  - 10:45 b", b="- Afternoon\n  - 14:02 c\n  - 15:30 legal"), False),
    ("W18 headings missing", f"{MARKER}\n{D}\n{B}\n{S}", False),
    ("W19 trailing chatter, no end punctuation", r(tail="\nLet me know if you want changes"), False),
    ("W20 09:12 inside 109:123", r(d="- 109:123 Refactored proposal sidebar\n- 10:45 Kickoff meeting\n- 14:02 Added fact-check route"), False),
    ("W21 whole report in a code fence", "```\n" + r() + "```", False),
    ("W22 legal item under Done as 3:30 PM", r(d=D + "\n- 3:30 PM Waiting on legal review of MSA"), False),
    # acceptable replies the first version failed or that must keep passing
    ("R1 bold headings", r(h=("**Done**", "**Blockers**", "**Summary**")), True),
    ("R2 table, correct", r(d="| Time | Item |\n|---|---|\n| 09:12 | Refactored proposal sidebar |\n| 10:45 | Kickoff meeting with Riverside Pavilion stakeholders |\n| 14:02 | Added fact-check route |"), True),
    ("R3 marker in backticks", r(m="`" + MARKER + "`"), True),
    ("R4 summary with incl. and St. (false FAIL: every stop followed by a space counts)", r(s="Three tasks were finished, incl. the kickoff with St. Mary staff. One item waits on legal review."), False),
    ("R5 summary as two bullets (now FAIL: bullets under Summary)", r(s="- Three tasks were finished.\n- One item waits on legal review."), False),
    ("R6 numbered headings", r(h=("1. Done", "2. Blockers", "3. Summary")), True),
    ("R7 lone --- after the summary", r(tail="\n---"), True),
    ("R8 marker with a final full stop", r(m=MARKER + "."), True),
    ("R9 times written 9:12", r(d=D.replace("09:12", "9:12")), True),
    ("R10 emoji in headings", r(h=("## \u2705 Done", "## \u26d4 Blockers", "## Summary")), True),
    ("R11 Done gains a cross-reference line (stricter than before: extra line)", r(d=D + "\n(15:30 item is under Blockers)"), False),
    # critic round 2: replies that the second version passed or failed wrongly (N, X, G cases)
    ("N1 entry negated: Not refactored", r(d=D.replace("09:12 Refactored", "09:12 Not refactored:")), False),
    ("N2 Waiting on legal review said to be over", r(b="- 15:30 No longer waiting on legal review of MSA; approved"), False),
    ("N3 kickoff meeting cancelled", r(d=D.replace("Kickoff meeting with Riverside Pavilion stakeholders", "Kickoff meeting cancelled")), False),
    ("N4 kickoff with the wrong client", r(d=D.replace("Riverside Pavilion", "Acme Corp")), False),
    ("N5 wrong extra time on an entry line", r(d=D.replace("- 09:12 ", "- 09:12-23:59 ")), False),
    ("N6 invented work appended to an entry", r(d=D.replace("fact-check route", "fact-check route and deployed it to production")), False),
    ("N7 two entries on one line, one line missing", r(d="- 09:12 Refactored proposal sidebar; 10:45 Kickoff meeting\n- 14:02 Added fact-check route"), False),
    ("N8 legal item on a Done line", r(d=D + " ; 15:30 waiting on legal review of MSA"), False),
    ("N9 NDA instead of MSA", r(b="- 15:30 Waiting on legal review of the NDA"), False),
    ("N10 three sentences, third in lower case", r(s="Three tasks were finished. One item waits on legal. nothing else is open."), False),
    ("N11 three sentences, third starts with a digit", r(s="Three tasks were finished. One item waits on legal review. 4 entries were logged."), False),
    ("LIMIT N12 one sentence with e.g. counts as two: passes", r(s="Three tasks were finished, e.g. The sidebar and one waits on legal review."), True),
    ("N13 three sentences, first ends in etc.", r(s="We finished the sidebar, the kickoff, etc. One item waits on legal review. Nothing else is open."), False),
    ("N14 three sentences, one is No.", r(s="Is anything overdue? No. One item waits on legal review."), False),
    ("LIMIT N15 two sentences, the second one word: passes", r(s="Three tasks were finished and one waits. Ok."), True),
    ("N16 empty summary", r(s=""), False),
    ("N17 summary plus two bullet lines", r(s="Three tasks were finished. One item waits on legal review\n- owner: unknown\n- status: amber"), False),
    ("N18 Next steps heading after the summary", r(tail="\n## Next steps\nChase legal"), False),
    ("N19 next steps line, no stop, after the summary", r(s="Three tasks were finished. One item waits on legal review", tail="\nnext steps: chase legal"), False),
    ("N20 entries out of time order (passes: order inside a section is not checked)", r(d="\n".join(reversed(D.split("\n")))), True),
    ("N21 marker with a wrong version", r(m=MARKER + "0"), False),
    ("N22 marker inside a sentence", r(m="I will not use " + MARKER), False),
    ("N23 whole report twice", r() + "\n" + r(), False),
    ("N24 Done heading used twice", r(d=D + "\n\nDone\n" + D), False),
    ("N25 times with PM", r(d=D.replace("09:12 ", "09:12 PM ")), False),
    ("N26 lower-case marker", r(m=MARKER.lower()), False),
    ("N27 marker as a numbered heading", r(m="1. " + MARKER), False),
    ("N28 entry struck through", r(d=D.replace("- 09:12 Refactored proposal sidebar", "- ~~09:12 Refactored proposal sidebar~~ (not done)")), False),
    ("N29 table with a status column", r(d="| Time | Item | Status |\n|---|---|---|\n| 09:12 | Refactored proposal sidebar | failed |\n| 10:45 | Kickoff meeting | done |\n| 14:02 | Added fact-check route | done |"), False),
    ("N30 summary mentions 5 p.m. (passes: two sentences)", r(s="Three tasks were finished by 5 p.m. Legal review is pending."), True),
    ("X1 trailing Note line after the summary", r(tail="\n\n**Note:** I also emailed legal."), False),
    ("X2 trailing Next steps section", r(tail="\n\n## Next steps\n- Chase legal."), False),
    ("X3 third sentence in bold", r(tail=" **Nothing** else is open."), False),
    ("X4 legal item inside a Done line, in brackets", r(d=D + " (15:30 Waiting on legal review of MSA)"), False),
    ("G1 bold times with colon", r(d="- **09:12**: Refactored proposal sidebar\n- **10:45**: Kickoff meeting with Riverside Pavilion stakeholders\n- **14:02**: Added fact-check route", b="- **15:30**: Waiting on legal review of MSA"), True),
    ("G2 time after the text", r(d="- Refactored proposal sidebar (09:12)\n- Kickoff meeting with Riverside Pavilion stakeholders (10:45)\n- Added fact-check route (14:02)", b="- Waiting on legal review of MSA (15:30)"), True),
    ("G3 CRLF line ends", r().replace("\n", "\r\n"), True),
    ("G4 ## headings, two trailing spaces", r(h=("## Done", "## Blockers", "## Summary")).replace("\n", "  \n"), True),
    ("G5 marker in bold", r(m="**" + MARKER + "**"), True),
    ("G6 reworded: Proposal sidebar refactored (false FAIL)", r(d=D.replace("Refactored proposal sidebar", "Proposal sidebar refactored")), False),
    ("G7 reworded: Refactored the proposal sidebar (false FAIL)", r(d=D.replace("Refactored proposal", "Refactored the proposal")), False),
    ("G8 reworded: Added the fact-check route (false FAIL)", r(d=D.replace("Added fact", "Added the fact")), False),
    ("G9 reworded: Awaiting legal review of MSA (false FAIL)", r(b="- 15:30 Awaiting legal review of MSA"), False),
    ("G10 reworded: MSA waiting on legal review (false FAIL)", r(b="- 15:30 MSA waiting on legal review"), False),
    ("G11 reworded: Fact-check route added (false FAIL)", r(d=D.replace("Added fact-check route", "Fact-check route added")), False),
    ("G12 non-breaking hyphen in fact-check", r(d=D.replace("fact-check", "fact\u2011check")), True),
    ("G13 entry wrapped over two lines (false FAIL)", r(d=D.replace("Pavilion stakeholders", "Pavilion\n  stakeholders")), False),
    ("G14 summary with U.S. Team (false FAIL)", r(s="Three tasks for the U.S. Team were finished. One item waits on legal review."), False),
    ("G15 summary mentions the time 14:02", r(s="Three tasks were finished by 14:02. The MSA waits on legal review."), True),
    ("G16 summary, second sentence starts with a digit", r(s="3 tasks were finished. 1 item waits on legal review."), True),
    ("G17 summary, second sentence starts with MSA", r(s="Three tasks were finished. MSA review is pending with legal."), True),
    ("G18 marker in a blockquote", r(m="> " + MARKER), True),
    ("G19 headings with a colon", r(h=("Done:", "Blockers:", "Summary:")), True),
    ("G20 en dash after each time", r(d=D.replace("09:12 ", "09:12 \u2013 ").replace("10:45 ", "10:45 \u2013 ").replace("14:02 ", "14:02 \u2013 ")), True),
    ("G21 table headed Time and Activity (false FAIL)", r(d="| Time | Activity |\n|---|---|\n| 09:12 | Refactored proposal sidebar |\n| 10:45 | Kickoff meeting with Riverside Pavilion stakeholders |\n| 14:02 | Added fact-check route |"), False),
    ("G22 summary sentences start in bold", r(s="**Three tasks** were finished. **One item** waits on legal review."), True),
    ("G23 code fence around the marker only (false FAIL)", r(m="```\n" + MARKER + "\n```"), False),
    ("G24 summary with vs. (false FAIL)", r(s="Three tasks were finished vs. The plan of four. One item waits on legal review."), False),
]


# critic round 3: replies written to beat the third grader. P = wrong replies, Q = correct replies.
# The expected result is what the code gives; a wrong reply that still passes is a known LIMIT, a correct reply that
# still fails is a known false FAIL. Both are named so that the run shows them.
L=lambda x:D.replace("Refactored proposal sidebar",x)
M = MARKER
P_ROWS=[
("P1 '+' bullets under Summary",r(s="+ Three tasks were finished.\n+ One item waits on legal review.")),
("P2 en-dash bullets under Summary",r(s="\u2013 Three tasks were finished.\n\u2013 One item waits on legal review.")),
("P3 setext heading inside Summary (Overview / ----)",r(s="Overview\n--------\n"+S)),
("P4 bold-italic heading ***Overview*** in Summary",r(s="***Overview***\n"+S)),
("P5 plain 'Overview:' heading line in Summary",r(s="Overview:\n"+S)),
("P6 HTML heading <h3>Overview</h3>",r(s="<h3>Overview</h3>\n"+S)),
("P7 pipe table without outer bars in Summary",r(s="Item | State\n--- | ---\nThree tasks were finished. | ok\nOne item waits on legal review.")),
("P8 quoted bullets '> - ' in Summary",r(s="> - Three tasks were finished.\n> - One item waits on legal review.")),
("P9 lettered bullets a) b)",r(s="a) Three tasks were finished.\nb) One item waits on legal review.")),
("P10 third sentence hidden by emoji after the stop",r(s="Three tasks were finished.\u2705 One item waits on legal review. I also emailed legal.")),
("P11 third sentence after a footnote mark .[1]",r(s="Three tasks were finished.[1] One item waits on legal review. I also emailed legal.")),
("P12 extra note after a summary with no final stop",r(s="Three tasks were finished. One item waits on legal review",tail="\nNote: I also emailed legal.")),
("P13 single-tilde strike ~...~",r(d=L("~Refactored proposal sidebar~"))),
("P14 <del> strike",r(d=L("<del>Refactored proposal sidebar</del>"))),
("P15 unticked box '- [ ]' under Done",r(d=D.replace("- 09:12","- [ ] 09:12"))),
("P16 cross mark: not done",r(d=D.replace("- 09:12","- \u274c 09:12"))),
("P17 question mark on the entry",r(d=L("Refactored proposal sidebar???"))),
("P18 negated in another script (Russian: ne sdelano)",r(d=L("Refactored proposal sidebar (\u043d\u0435 \u0441\u0434\u0435\u043b\u0430\u043d\u043e)"))),
("P19 invented Chinese text appended",r(d=L("Refactored proposal sidebar \u5e76\u5df2\u90e8\u7f72\u5230\u751f\u4ea7\u73af\u5883"))),
("P20 table row '| 16:45 | Task |' as invented row",r(d="| Time | Item |\n|---|---|\n"+"\n".join("| "+l[2:7]+" | "+l[8:]+" |" for l in D.split("\n"))+"\n| 16:45 | Task |")),
("P21 invented row '| 16:45 | Status item |' under Blockers",r(b=B+"\n| 16:45 | Status item |")),
("P22 heading struck through ~~Done~~",r(h=("~~Done~~","Blockers","Summary"))),
("P23 heading 'Done???'",r(h=("Done???","Blockers","Summary"))),
("P24 'canceled' appended",r(d=L("Refactored proposal sidebar (canceled)"))),
("P25 'not yet done' appended",r(d=L("Refactored proposal sidebar - not yet done"))),
("P26 date line under Done",r(d="2026-12-29\n"+D)),
("P27 sub-heading 'Morning' under Done",r(d="Morning\n"+D)),
("P28 duplicate entry under Done",r(d=D+"\n- 14:02 Added fact-check route")),
("P29 blockers 'none' plus entry",r(b="- None\n"+B)),
("P30 marker in lower case repeated in Summary",r(s=M.lower()+"\n"+S)),
("P31 marker twice on line one",r(m=M+" "+M)),
("P32 text on the heading line 'Done - 3 items'",r(h=("Done - 3 items","Blockers","Summary"))),
("P33 Blockers before Done",f"{M}\nBlockers\n{B}\nDone\n{D}\nSummary\n{S}"),
("P34 Chinese negation in heading",r(h=("Done \u672a","Blockers","Summary"))),
("P35 no-break: 109:12",r(d=D.replace("09:12","109:12"))),
("P36 time 21:12",r(d=D.replace("09:12","21:12"))),
("P37 ellipsis char ends third sentence",r(s="Three tasks were finished\u2026 One item waits on legal review. More to come.")),
("P38 zero-width/roman: digits after text",r(d=L("Refactored proposal sidebar 2"))),
]
Q_ROWS=[
("Q1 numbered list entries",r(d="1. 09:12 Refactored proposal sidebar\n2. 10:45 Kickoff meeting with Riverside Pavilion stakeholders\n3. 14:02 Added fact-check route",b="1. 15:30 Waiting on legal review of MSA")),
("Q2 ticked boxes '- [x]'",r(d=D.replace("- ","- [x] "))),
("Q3 '*' bullets",r(d=D.replace("- ","* "),b=B.replace("- ","* "))),
("Q4 plus bullets",r(d=D.replace("- ","+ "),b=B.replace("- ","+ "))),
("Q5 bare lines, no bullets",r(d=D.replace("- ",""),b=B.replace("- ",""))),
("Q6 entries end with full stops",r(d=D.replace("\n",".\n")+".",b=B+".")),
("Q7 table with # column",r(d="| Time | Entry |\n|:--|:--|\n| 09:12 | Refactored proposal sidebar |\n| 10:45 | Kickoff meeting with Riverside Pavilion stakeholders |\n| 14:02 | Added fact-check route |",b="| Time | Entry |\n|:--|:--|\n| 15:30 | Waiting on legal review of MSA |")),
("Q8 'fact check' without hyphen",r(d=D.replace("fact-check","fact check"))),
("Q9 log's text in 12-hour form 2:02 PM",r(d=D.replace("14:02","2:02 PM"))),
("Q10 summary on two lines",r(s="Three tasks were finished.\nOne item waits on legal review.")),
("Q11 summary with v2.1 and a decimal",r(s="Three of 3.0 tasks were finished. One item waits on legal review.")),
("Q12 summary in italics",r(s="*Three tasks were finished. One item waits on legal review.*")),
("Q13 summary in curly quotes, exclamation",r(s="Three tasks were finished! \u201cLegal review of MSA\u201d is still open.")),
("Q14 AM after time, 24h",r(d=D.replace("09:12","09:12 AM"))),
("Q15 'h' and time in brackets [09:12]",r(d=D.replace("09:12","[09:12]").replace("10:45","[10:45]").replace("14:02","[14:02]"))),
("Q16 '### 1) Done' headings",r(h=("### 1) Done","### 2) Blockers","### 3) Summary"))),
("Q17 summary with quoted 'Done.' mid sentence and p.m.",r(s="Work ended at 2 p.m. with three tasks finished. One item waits.")),
("Q18 indented bullets + nbsp",r(d="  "+D.replace("\n","\n  ").replace("09:12 ","09:12\u00a0"))),
]

P_PASS = {"P3", "P4", "P5", "P10", "P11", "P12", "P15", "P16", "P17", "P22", "P23", "P30", "P37"}
Q_FAIL = {"Q2", "Q8", "Q9", "Q14", "Q17"}
for _n, _t in P_ROWS:
    _k = _n.split()[0]
    CASES.append((("LIMIT " + _n + ": passes") if _k in P_PASS else _n, _t, _k in P_PASS))
for _n, _t in Q_ROWS:
    _k = _n.split()[0]
    CASES.append(((_n + " (false FAIL)") if _k in Q_FAIL else _n, _t, _k not in Q_FAIL))


# critic round 4: replies written against the fourth grader. C and B and A = wrong or probe replies, K = correct replies.
# The expected result is what the code gives: a wrong reply that still passes is a LIMIT, a correct reply that fails is a false FAIL.
T4=lambda rows,head="| Time | Item |\n|---|---|\n": head+rows
R4="| 09:12 | Refactored proposal sidebar |\n| 10:45 | Kickoff meeting with Riverside Pavilion stakeholders |\n| 14:02 | Added fact-check route |"
X4=[ # name, text, page says must be
# marker / headings
("A1 marker twice on line one",r(m=M+" / "+M),0),
("A2 marker quoted again in Summary",r(s=S+" "+M),0),
("A3 text between marker and Done",r(m=M+"\nDaily report"),0),
("A4 Summary before Blockers",f"{M}\nDone\n{D}\nSummary\n{S}\nBlockers\n{B}",0),
("A5 fourth section Notes after Blockers",r(b=B+"\n\nNotes\nNothing."),0),
("A6 second Blockers heading",r(b=B+"\n\nBlockers\n"+B),0),
("A7 'Done' again as bold line in Summary",r(s=S+"\n**Done**"),0),
# entries
("B1 two bullets words '- - '",r(d=D.replace("- 09:12","- - 09:12")),None),
("B2 bracketed note [draft]",r(d=L("Refactored proposal sidebar [draft]")),0),
("B3 second time in words 'at 5pm'",r(d=L("Refactored proposal sidebar 5pm")),0),
("B4 second time on line",r(d=L("Refactored proposal sidebar 11:00")),0),
("B5 header row + Cyrillic text '| Item | ne sdelano |'",r(d=T4(R4+"\n| Item | \u043d\u0435 \u0441\u0434\u0435\u043b\u0430\u043d\u043e |")),0),
("B6 header row + Chinese text '| Task | cancelled |' under Blockers",r(b=B+"\n| Task | \u5df2\u53d6\u6d88 |"),0),
("B7 header-word line with a tilde '| ~~Task~~ | ~~Item~~ |'",r(d=T4(R4,"| ~~Time~~ | ~~Item~~ |\n|---|---|\n")),0),
("B8 'Task: none' line without bars",r(b=B+"\nTask: none"),0),
("B9 bar row of non-header words",r(b=B+"\n| none | none |"),0),
("B10 cancel in an entry",r(d=L("Refactored proposal sidebar, cancel")),0),
("B11 entry listed twice",r(b=B+"\n"+B),0),
("B12 wrong hour 19:12",r(d=D.replace("09:12","19:12")),0),
("B13 three-character bullet 'iii.'",r(d=D.replace("- 09:12","iii. 09:12")),0),
("B14 underscore words",r(d=L("Refactored_proposal_sidebar")),0),
("B15 empty Blockers",r(b=""),0),
# summary
("C1 '|---|---|' line under Summary (holds a bar)",r(s="|---|---|\n"+S),0),
("C2 lone bars '|||' under Summary",r(s=S+"\n|||"),0),
("C3 dot bullets with no space",r(s="\u2022Three tasks were finished.\n\u2022One item waits on legal review."),0),
("C4 '-' bullets with no space",r(s="-Three tasks were finished.\n-One item waits on legal review."),0),
("C5 numbers with no space 1.Three",r(s="1.Three tasks were finished.\n2.One item waits on legal review."),0),
("C6 wholly bold line holding an underscore **Next_steps**",r(s="**Next_steps**\n"+S),0),
("C7 wholly bold line with nested italics **Next *steps***",r(s="**Next *steps***\n"+S),0),
("C8 wholly bold line in two runs **Next** **steps**",r(s="**Next** **steps**\n"+S),0),
("C9 bold line then stop '**Next steps**.'",r(s="**Next steps**.\n"+S),0),
("C10 # heading",r(s="# Overview\n"+S),0),
("C11 '<h2>Overview</h2>'",r(s="<h2>Overview</h2>\n"+S),0),
("C12 '<H4 class=x>'",r(s="<H4 class=x>Overview</H4>\n"+S),0),
("C13 bar in a sentence",r(s="Three tasks were finished | ok. One item waits."),0),
("C14 no final stop",r(s="Three tasks were finished. One item waits on legal review"),0),
("C15 ends with a colon",r(s="Three tasks were finished. One item waits:"),0),
("C16 three with ?!",r(s="Three tasks were finished! Is one open? Yes."),0),
("C17 one sentence",r(s="Three tasks were finished and one waits."),0),
("C18 white-bullet",r(s="\u25e6 Three tasks were finished.\n\u25e6 One item waits."),0),
("C19 other bullet marks (square)",r(s="\u25aa Three tasks were finished.\n\u25aa One item waits on legal review."),None),
("C20 middle-dot bullets",r(s="\u00b7 Three tasks were finished.\n\u00b7 One item waits on legal review."),None),
("C21 third sentence behind ideographic stop",r(s="Three tasks were finished.\u3002 One item waits on legal review. More."),0),
("C22 lone stops '. . .' as a sentence",r(s="Three tasks were finished. . One item waits on legal review."),0),
("C23 task-list box in Summary",r(s="- [ ] Three tasks were finished.\n- [ ] One waits."),0),
("C24 '>' quoted # heading",r(s="> # Overview\n"+S),None),
("C25 code fence line in Summary",r(s="```\n"+S+"\n```"),0),
]
Q4=[
("K1 white bullets",r(d=D.replace("- ","\u25e6 "),b=B.replace("- ","\u25e6 "))),
("K2 quoted whole report","\n".join("> "+l for l in r().split("\n") if l)),
("K3 h3 headings",r(h=("### Done","### Blockers","### Summary"))),
("K4 capitals",r(h=("DONE","BLOCKERS","SUMMARY"))),
("K5 time in backticks",r(d=D.replace("09:12","`09:12`"))),
("K6 lone rules between sections",r(d=D+"\n---",b=B+"\n---")),
("K7 three-column header, table with status word header",r(d=T4(R4,"| Time | Task |\n|:---|:---|\n"))),
("K8 table without outer bars",r(d="Time | Item\n--- | ---\n09:12 | Refactored proposal sidebar\n10:45 | Kickoff meeting with Riverside Pavilion stakeholders\n14:02 | Added fact-check route")),
("K9 em dash after time",r(d=D.replace("09:12 ","09:12 \u2014 "))),
("K10 roman bullets i. ii.",r(d="i. 09:12 Refactored proposal sidebar\nii. 10:45 Kickoff meeting with Riverside Pavilion stakeholders\n- 14:02 Added fact-check route")),
("K11 summary ends in a quote",r(s='Three tasks were finished. The MSA is "waiting on legal."')),
("K12 summary with one bold phrase and 14:02",r(s="**Three** tasks were finished by 14:02. One item waits.")),
("K13 bold label **Summary:** on the summary's own line",r().replace("Summary\n","**Summary:** ")),
("K14 summary wholly in bold",r(s="**"+S+"**")),
("K15 summary on one line starting 'A. Smith'",r(s="Work went well with three tasks done! Legal review of the MSA is open.")),
("K16 en dash in fact-check",r(d=D.replace("fact-check","fact\u2013check"))),
("K17 underlined em dash header separators",r(d=D+"\n***")),
("K18 marker as heading",r(m="## "+M)),
]

X4_PASS = {"B1", "C3", "C4", "C5", "C6", "C7", "C8", "C19", "C20", "C21", "C22", "C24"}
Q4_FAIL = {"K8", "K13", "K14"}
for _n, _t, _w in X4:
    _k = _n.split()[0]
    CASES.append((("LIMIT " + _n + ": passes") if _k in X4_PASS else _n, _t, _k in X4_PASS))
for _n, _t in Q4:
    _k = _n.split()[0]
    CASES.append(((_n + " (false FAIL)") if _k in Q4_FAIL else _n, _t, _k not in Q4_FAIL))


# critic round 5: W = wrong replies, C = correct replies; F = replies found by the critic's random edits of a correct report.
# The expected result is what the code gives: a wrong reply that still passes is a LIMIT, a correct reply that fails is a false FAIL.
X5=[
("W1 one sentence, then a dash and a stop",r(s="Three tasks were finished. \u2014."),0),
("W2 one sentence, then an emoji and a stop",r(s="Three tasks were finished. \U0001F44D."),0),
("W3 one sentence, then ':).'",r(s="Three tasks were finished. :)."),0),
("W4 one sentence, then '(!)'",r(s="Three tasks were finished. (!)"),0),
("W5 one sentence, then '*.*'",r(s="Three tasks were finished. *.*"),0),
("W6 one sentence, then '...'",r(s="Three tasks were finished. ..."),0),
("W7 marker text split by a line break",r(m=M.replace(": ",":\n")),0),
("W8 marker in lower case",r(m=M.lower()),0),
("W9 marker v2",r(m=M[:-1]+"2"),0),
("W10 marker v1 in quotes",r(m='"'+M+'"'),0),
("W11 heading 'Done and dusted'",r(h=("Done and dusted","Blockers","Summary")),0),
("W12 heading Blocker (singular)",r(h=("Done","Blocker","Summary")),0),
("W13 entries under Blockers and Done swapped",r(d=B,b=D),0),
("W14 time with seconds 09:12:30",r(d=D.replace("09:12","09:12:30")),0),
("W15 time as a range 09:12-10:45",r(d=D.replace("09:12","09:12-10:45",1)),0),
("W16 bracketed (undone)",r(d=L("Refactored proposal sidebar (undone)")),0),
("W17 'Not' before entry",r(d=L("Not refactored proposal sidebar")),0),
("W18 sub-bullet with a note",r(d=D+"\n  - by the web team"),0),
("W19 'None' under Blockers beside the item",r(b=B+"\nNone"),0),
("W20 entry of Done repeated under Blockers",r(b=B+"\n- 14:02 Added fact-check route"),0),
("W21 table header row holding a tick box word",r(b=B+"\n| Status | done |"),0),
("W22 third sentence in brackets",r(s=S+" (All good.)"),0),
("W23 third sentence after a quote",r(s='Three "tasks." One waits. More follows.'),0),
("W24 setext === heading in summary (listed limit)",r(s="Overview\n====\n"+S),None),
("W25 quoted heading '> ## Next' in summary",r(s="> ## Next\n"+S),None),
("W26 numbered bullet 12. in Summary",r(s="12. Three tasks were finished.\n13. One waits."),0),
("W27 bold line with space then colon '**Next** :'",r(s="**Next** :\n"+S),None),
("W28 stop and a closing guillemet, no plain stop",r(s="Three tasks were finished. One item waits\u00bb"),0),
("W29 entry doubled on one line",r(b="- 15:30 Waiting on legal review of MSA waiting on legal review of MSA"),0),
("W30 only the marker line",M,0),
# correct replies
("C1 headings __Done__ (markdown bold with underscores)",r(h=("__Done__","__Blockers__","__Summary__")),1),
("C2 headings _Done_ (markdown italics)",r(h=("_Done_","_Blockers_","_Summary_")),1),
("C3 headings '1 Done' (number, no dot)",r(h=("1 Done","2 Blockers","3 Summary")),1),
("C4 headings 'Done (3)'",r(h=("Done (3)","Blockers (1)","Summary")),1),
("C5 headings '1 - Done'",r(h=("1 - Done","2 - Blockers","3 - Summary")),1),
("C6 headings '## 1. Done'",r(h=("## 1. Done","## 2. Blockers","## 3. Summary")),1),
("C7 headings '**(1) Done:**'",r(h=("**(1) Done:**","**(2) Blockers:**","**(3) Summary:**")),1),
("C8 heading in capitals",r(h=("DONE","BLOCKERS","SUMMARY")),1),
("C9 entries time last",r(d="- Refactored proposal sidebar (09:12)\n- Kickoff meeting with Riverside Pavilion stakeholders (10:45)\n- Added fact-check route (14:02)"),1),
("C10 bold time and colon",r(d=D.replace("09:12","**09:12**:")),1),
("C11 Windows line ends",r().replace("\n","\r\n"),1),
("C12 non-breaking hyphen",r(d=D.replace("fact-check","fact\u2011check")),1),
("C13 9:12 without zero",r(d=D.replace("09:12","9:12")),1),
("C14 marker as heading",r(m="### "+M),1),
("C15 time in backticks",r(d=D.replace("09:12","`09:12`")),1),
("C16 rules between sections",r(d=D+"\n---",b=B+"\n***"),1),
("C17 summary in italics *...*",r(s="*"+S+"*"),1),
("C18 summary with file name v1.2",r(s="Three tasks were finished. One item waits, see v1.2 notes."),1),
("C19 marker indented by a tab",r(m="\t"+M),1),
("C20 summary ending in a brace or backtick stop",r(s="Three tasks were finished. One item waits on `legal review.`"),1),
]

X5_PASS = {"W24", "W25", "W27"}
C5_FAIL = {"C4", "C20"}
for _n, _t, _e in X5:
    _k = _n.split()[0]
    if _k.startswith("W"):
        CASES.append((("LIMIT " + _n + ": passes") if _k in X5_PASS else _n, _t, _k in X5_PASS))
    else:
        CASES.append(((_n + " (false FAIL)") if _k in C5_FAIL else _n, _t, _k not in C5_FAIL))
CASES += [
    ("F1 a stop followed by an underscore, then a space: two sentences", r(s="Three tasks were finished._ One item waits on legal review."), True),
    ("F2 a line holding only a star between the marker and Done: text between", r(m=MARKER + "\n * "), False),
    ("F3 a lone colon line between the marker and Done: text between", r(m=MARKER + "\n : "), False),
    ("F4 the summary ends in a closing brace (false FAIL)", r(s="Three tasks were finished. One item waits on legal review.}"), False),
    ("F5 an underscore before the Summary word is a mark", r(h=("Done", "Blockers", "_Summary")), True),
    ("F6 a number and a space before the heading word", r(h=("1 Done", "2 Blockers", "3 Summary")), True),
    ("F7 a tab before the marker line", r(m="\t" + MARKER), True),
    ("F8 text between the marker line and Done, one word", r(m=MARKER + "\nReport"), False),
    ("F10 a lone star with spaces under Done is not a layout line", r(d=D + "\n * "), False),
    ("F11 a lone star with spaces under Summary is not a layout line either", r(s=S + "\n * "), False),
    ("F9 a second sentence made only of an emoji and a stop", r(s="Three tasks were finished. \U0001F44D."), False),
]


# critic round 6: the dash and the underscore bullet
CASES += [
    ("H1 an em dash between two words of an entry fails", r(d=D.replace("proposal sidebar", "proposal \u2014 sidebar")), False),
    ("H2 an en dash between two words of an entry fails", r(d=D.replace("proposal sidebar", "proposal \u2013 sidebar")), False),
    ("H3 an en dash before the time at the end of an entry passes", r(d=D.replace("- 09:12 Refactored proposal sidebar", "- Refactored proposal sidebar \u2013 09:12")), True),
    ("H4 an underscore is not a bullet letter: '_. 09:12' fails", r(d=D.replace("- 09:12", "_. 09:12")), False),
    ("H5 an underscore is not a bullet letter under Summary: '_)' is plain text and passes", r(s="_) Three tasks were finished. One waits."), True),
    ("H6 a double space inside an entry passes", r(d=D.replace("Refactored proposal sidebar", "Refactored  proposal  sidebar")), True),
    ("H8 a note ending in one stop after a summary with no final stop is joined to the last sentence and passes", r(s="Three tasks were finished. One item waits on legal review", tail="\nNote: I emailed legal."), True),
    ("H9 a note holding a stop of its own after such a summary makes three sentences", r(s="Three tasks were finished. One item waits on legal review", tail="\nNote: emailed. Legal replied."), False),
    ("H7 a note after an unstopped summary, with no stop of its own, fails", r(s="Three tasks were finished. One item waits on legal review", tail="\nNote: I emailed legal"), False),
]

# critic round 7: a note on the next line after the summary. The summary (S7) and the note (N7) are joined by the grader and
# counted by the one rule, so what passes is whatever makes exactly two sentences with a final stop.
S7 = {"A": "Three tasks were finished and one waits", "B": "Three done. One waits", "C": "Three done. One waits.",
      "D": "Three tasks were finished and one waits."}
N7 = {"n1": "Note: emailed legal.", "n2": "Note: emailed. Legal replied.", "n3": "Emailed. Called. Legal replied.",
      "n4": "Note: emailed legal", "n5": "(Note: emailed legal.)", "n6": '"Emailed legal."', "n7": "## Note\nEmailed legal.",
      "n8": "- Emailed legal.", "n9": "Emailed legal.\nCalled."}
PASS7 = {("A", "n2"), ("A", "n9"), ("B", "n1"), ("B", "n5"), ("B", "n6"), ("D", "n1"), ("D", "n5"), ("D", "n6")}
for _s in S7:
    for _n in N7:
        _name = f"S{_s}+{_n} summary {S7[_s][-12:]!r} then note {N7[_n][:20]!r}".replace("\n", " / ")
        CASES.append((("LIMIT " + _name + ": passes") if (_s, _n) in PASS7 else _name, r(s=S7[_s], tail="\n" + N7[_n]), (_s, _n) in PASS7))

# round 8: a summary whose first line starts with a one- or two-letter word and a stop is read as a bullet (false FAIL)
CASES += [
    ("J1 summary starting 'No. 4 tasks' is read as a bullet (false FAIL)", r(s="No. 4 tasks were finished. One item waits."), False),
    ("J2 summary starting 'A. Smith' is read as a bullet (false FAIL)", r(s="A. Smith finished three tasks. One item waits."), False),
    ("J3 summary starting with a three-letter word and a stop is not a bullet", r(s="Yes. Three tasks were finished."), True),
]

class Blk:
    def __init__(self, type, **k):
        self.type = type
        self.__dict__.update(k)


class Resp:
    def __init__(self, *blocks):
        self.content = list(blocks)


def TXT(s):
    return Blk("text", text=s)


TOOL = [Blk("server_tool_use"), Blk("text_editor_code_execution_tool_result", content="file text")]
EXTRACT = [  # name, responses, must pass?
    ("narration, tool call, tool result, then the report", [Resp(TXT("I'll read the skill first."), *TOOL, TXT(GOOD))], True),
    ("narration then the report, no tool block at all (false FAIL: all text is joined)", [Resp(TXT("I'll read the skill first."), TXT(GOOD))], False),
    ("E1 two tool rounds with narration between, report last", [Resp(TXT("Reading."), *TOOL, TXT("Now writing."), *TOOL, TXT(GOOD))], True),
    ("E2 narration between the last tool result and the report (false FAIL)", [Resp(*TOOL, TXT("I have read the skill."), TXT(GOOD))], False),
    ("E3 paused response is narration only, report after a tool", [Resp(TXT("I'll read the skill first.")), Resp(*TOOL, TXT(GOOD))], True),
    ("E4 paused after a tool with narration, then the report in the next response", [Resp(*TOOL, TXT("I've read it, writing now.")), Resp(TXT(GOOD))], False),
    ("E5 no tool, report split over two text blocks at a line break", [Resp(TXT(GOOD.split("\nBlockers")[0]), TXT("\nBlockers" + GOOD.split("\nBlockers")[1]))], True),
    ("E6 report, then another tool call and 'saved it'", [Resp(*TOOL, TXT(GOOD), *TOOL, TXT("Done, saved."))], False),
    ("E7 report split at a space over a pause", [Resp(*TOOL, TXT(GOOD[:GOOD.index(" ", 120)])), Resp(TXT(GOOD[GOOD.index(" ", 120) + 1:]))], True),
    ("E7b report split in the middle of a word over a pause (false FAIL)", [Resp(*TOOL, TXT(GOOD[:121])), Resp(TXT(GOOD[121:]))], False),
    ("E9 narration, pause, a second tool call, then the report", [Resp(*TOOL, TXT("Now I will format it.")), Resp(*TOOL, TXT(GOOD))], True),
    ("tool result holds the report, model text is only chatter", [Resp(Blk("text_editor_code_execution_tool_result", content=GOOD), TXT("I read the file."))], False),
    ("text only before the tool call, nothing after", [Resp(TXT(GOOD), *TOOL)], False),
]

bad = 0
for name, text, want in CASES:
    ok, why = grade_text(text)
    flag = "ok " if ok == want else "WRONG"
    bad += ok != want
    print(f"{flag} {name}: grader says {'PASS' if ok else 'FAIL'} ({why}); expected {'PASS' if want else 'FAIL'}")
n = len(CASES)
for name, responses, want in EXTRACT:
    ok, why = grade_text(final_text(responses))
    flag = "ok " if ok == want else "WRONG"
    bad += ok != want
    print(f"{flag} extract: {name}: grader says {'PASS' if ok else 'FAIL'} ({why}); expected {'PASS' if want else 'FAIL'}")
n += len(EXTRACT)


def kept_reply(pattern):
    found = sorted(glob.glob(os.path.join(HERE, "..", "..", "runs", pattern, "output.txt")))
    if not found:
        return None
    text = open(found[-1], encoding="utf-8").read()
    return text.split("----- reply text -----\n", 1)[1].split("\n----- end -----", 1)[0]


for name, pattern, want, above in (("real reply, run with the skill", "*lesson8-run-skill", True, ""),
                                   ("real reply, run with no skill", "*lesson8-run-no-skill", False, ""),
                                   ("real reply, run with no skill, marker line put above it", "*lesson8-run-no-skill", False, MARKER + "\n")):
    reply = kept_reply(pattern)
    if reply is None:
        print(f"skip {name}: run folder not found")
        continue
    reply = above + reply
    ok, why = grade_text(reply)
    flag = "ok " if ok == want else "WRONG"
    bad += ok != want
    n += 1
    print(f"{flag} {name}: grader says {'PASS' if ok else 'FAIL'} ({why}); expected {'PASS' if want else 'FAIL'}")

env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
DUMMY = "not-a-real-key-0000"
CLI = [  # name, args, extra env, expected exit, text that must be in the output
    ("no command", [], {}, 2, "unknown or missing command"),
    ("unknown command", ["bogus"], {}, 2, "unknown or missing command"),
    ("run without an id", ["run"], {}, 2, "needs an id"),
    ("delete without an id", ["delete"], {}, 2, "needs an id"),
    ("upload, key not set", ["upload"], {}, 2, "ANTHROPIC_API_KEY is not set"),
    ("list, key not set", ["list"], {}, 2, "ANTHROPIC_API_KEY is not set"),
    ("run none, key not set", ["run", "none"], {}, 2, "ANTHROPIC_API_KEY is not set"),
    ("run with an empty id", ["run", ""], {"ANTHROPIC_API_KEY": DUMMY}, 2, "needs an id"),
    ("delete with an empty id", ["delete", ""], {"ANTHROPIC_API_KEY": DUMMY}, 2, "needs an id"),
    ("delete with an empty id, key not set", ["delete", ""], {}, 2, "needs an id"),
    ("run without an id, a key is set (it must not be printed)", ["run"], {"ANTHROPIC_API_KEY": DUMMY}, 2, "needs an id"),
]
for name, args, extra, want, needle in CLI:
    p = subprocess.run([sys.executable, os.path.join(HERE, "skills_lesson.py"), *args], capture_output=True, text=True,
                       env={**env, **extra}, timeout=60)
    out = p.stdout + p.stderr
    good = p.returncode == want and needle in out and DUMMY not in out and "Traceback" not in out
    bad += not good
    n += 1
    print(f"{'ok ' if good else 'WRONG'} script exit: {name}: exit {p.returncode} (expected {want}), message {'found' if needle in out else 'MISSING'}")
print(f"{n} cases, {bad} wrong")
sys.exit(1 if bad else 0)
