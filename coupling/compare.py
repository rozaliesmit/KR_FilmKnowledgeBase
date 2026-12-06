# compares OWL, the Datalog KB and the coupling per CQ
# run after export.py: python coupling/compare.py

import re
import shutil
import subprocess
import sys
from pathlib import Path

import rdflib

NS = "http://example.org/filmkb#"
COUPLING_DIR = Path(__file__).resolve().parent
MAIN_DIR = COUPLING_DIR.parent

# find nemo: first in the main folder (rozalie's nmo), then in coupling/, then on the PATH
NMO = None
for path in [MAIN_DIR / "nmo.exe", MAIN_DIR / "nmo", COUPLING_DIR / "nmo.exe", COUPLING_DIR / "nmo"]:
    if path.exists():
        NMO = str(path)
        break
if NMO is None:
    NMO = shutil.which("nmo")
if NMO is None:
    sys.exit("nemo (nmo) not found, put nmo or nmo.exe in the main folder of the repo")

# closed-world CQs: (predicate in the rules, label, OWL class with the same meaning or None)
CQS = [
    ("horrorFan", "CQ19 horror fans", "HorrorFan"),
    ("trilogy", "CQ15 trilogies", "Trilogy"),
    ("adaptation", "CQ5  adaptations", "Adaptation"),
    ("adaptationUnknownSource", "CQ5+ adaptation, book not named", None),
    ("directorialDebut", "CQ7  directorial debuts", None),
    ("suitableFor", "CQ8  suitable for the user's age", None),
    ("sameDirectorActor", "CQ18 actor with the same director twice", None),
    ("fictionFilm", "     fiction films (not a documentary)", "FictionFilm"),
    ("warningFreeFilm", "CQ10 no content warnings", "WarningFreeFilm"),
    ("familyFriendlyFilm", "CQ9  only mild warnings", "FamilyFriendlyFilm"),
    ("languageBlocked", "CQ11 language the user does not speak", None),
    ("recommend", "CQ22/23/26 recommended, not yet watched", None),
    ("nextInFranchise", "CQ25 next film in a started franchise", None),
    ("completedFranchise", "CQ20 watched a whole franchise", None),
    ("groupPick", "CQ27 films for the movie night", None),
    ("youngest", "CQ27 youngest group member", None),
    ("violation_sequelCycle", "CQ28 film that is its own sequel", None),
    ("violation_sequelPredecessor", "CQ28 sequel released before its predecessor", None),
]

# defined classes: OWL (HermiT) vs the Datalog KB, the coupling does not redefine these
CLASSES = [
    ("horrorFilm", "CQ1  horror films", "HorrorFilm"),
    ("europeanFilm", "CQ2  European films", "EuropeanFilm"),
    ("horrorComedy", "CQ3  horror comedies", "HorrorComedy"),
    ("remake", "CQ4  remakes", "Remake"),
    ("shortFilm", "CQ6  short films", "ShortFilm"),
    ("suitableFor12", "CQ8  suitable for 12", "SuitableFor12"),
    ("auteurFilm", "CQ12 written and directed by one person", "AuteurFilm"),
    ("sequel", "CQ13/14 sequels", "Sequel"),
    ("ensembleFilm", "CQ16 ensemble films", "EnsembleFilm"),
    ("actorDirector", "CQ17 actors who also directed", "ActorDirector"),
]


def short_name(text):
    # <http://example.org/filmkb#David> -> David
    return re.sub(r"<http://example\.org/filmkb#(\w+)>", r"\1", text)


def run_nemo(rule_file, folder):
    # runs a rule file with nemo and returns {predicate: set of answers} and the time
    # -e none: do not write the @export csv files, we only want the printed facts
    command = [NMO, "--print-facts", "idb", "-e", "none", "--report", "short", rule_file]
    output = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    if output.returncode != 0:
        print(output.stdout, output.stderr)
        sys.exit("nemo gave an error in " + rule_file)

    facts = {}
    timing = ""
    for line in (output.stdout + output.stderr).splitlines():
        line = line.strip()
        # a fact looks like: recommend(<...#David>, <...#BladeRunner>).
        # (nemo 0.10 puts a dot at the end, older versions do not)
        match = re.match(r"(\w+)\((.*)\)\.?$", line)
        if match:
            predicate = match.group(1)
            arguments = short_name(match.group(2)).replace(" ", "")
            if predicate not in facts:
                facts[predicate] = set()
            facts[predicate].add(arguments)
        elif line.startswith("Reasoning completed"):
            timing = line
    return facts, timing


def read_owl_classes():
    # which individuals belong to which class according to HermiT
    g = rdflib.Graph().parse(COUPLING_DIR / "inferred.ttl")
    members = {}
    for s, o in g.subject_objects(rdflib.RDF.type):
        class_name = str(o).replace(NS, "")
        if class_name not in members:
            members[class_name] = set()
        members[class_name].add(str(s).replace(NS, ""))
    return members


def show(values):
    if len(values) == 0:
        return "(none)"
    return ", ".join(sorted(values))


def in_datalog_kb(predicate, datalog_text):
    # true if datalogkb.rls has a rule for this predicate
    return re.search("^" + predicate + r"\(", datalog_text, re.M) is not None


datalog, datalog_time = run_nemo("datalogkb.rls", MAIN_DIR)
coupling, coupling_time = run_nemo("coupling.rls", COUPLING_DIR)
owl = read_owl_classes()
datalog_text = (MAIN_DIR / "datalogkb.rls").read_text()

print("Datalog KB :", datalog_time)
print("Coupling   :", coupling_time)
print()

print("=== Part 1: defined classes (OWL vs Datalog KB) ===")
print()
for predicate, label, owl_class in CLASSES:
    o = owl.get(owl_class, set())
    d = datalog.get(predicate, set())
    if o == d:
        same = "same"
    else:
        same = "only OWL: " + show(o - d) + " | only Datalog: " + show(d - o)
    print(f"{label:42} OWL {len(o):2}  Datalog {len(d):2}   {same}")

print()
print("=== Part 2: closed-world CQs (OWL vs Datalog KB vs coupling) ===")
print()
for predicate, label, owl_class in CQS:
    d = datalog.get(predicate, set())
    c = coupling.get(predicate, set())
    print(f"{label}   [{predicate}]")

    if owl_class is None:
        print("   OWL      : not expressible")
    else:
        print("   OWL      :", show(owl.get(owl_class, set())))

    if in_datalog_kb(predicate, datalog_text):
        print("   Datalog  :", show(d))
    else:
        print("   Datalog  : not in datalogkb.rls")

    print("   Coupling :", show(c))

    if in_datalog_kb(predicate, datalog_text) and d != c:
        if d - c:
            print("   -> only Datalog :", show(d - c))
        if c - d:
            print("   -> only Coupling:", show(c - d))
    print()