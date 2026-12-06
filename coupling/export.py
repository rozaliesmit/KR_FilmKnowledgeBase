# coupling step 1
# runs HermiT on filmkb.ttl + test.ttl and writes all facts about the
# named individuals (stated + inferred) to coupling/inferred.ttl
# run from the main folder: python coupling/export.py

import os
import tempfile
import time
from pathlib import Path

import rdflib
from rdflib import Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD
from owlready2 import Thing, ThingClass, World, sync_reasoner_hermit

NS = "http://example.org/filmkb#"
COUPLING_DIR = Path(__file__).resolve().parent
MAIN_DIR = COUPLING_DIR.parent


def is_ours(term):
    # true if the term is a name from our own ontology
    return isinstance(term, URIRef) and str(term).startswith(NS)


def get_schema_names(g):
    # all names of classes and properties (so we can skip them)
    names = set()
    for kind in [OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, RDFS.Datatype]:
        for s in g.subjects(RDF.type, kind):
            names.add(s)
    return names


def to_list(value):
    # functional properties give one value (or None) instead of a list
    if value is None:
        return []
    if isinstance(value, (str, Thing)) or not hasattr(value, "__iter__"):
        return [value]
    return list(value)


# 1. read the ontology and the test data into one graph
start = time.perf_counter()
g = rdflib.Graph()
g.parse(MAIN_DIR / "filmkb.ttl", format="turtle")
g.parse(MAIN_DIR / "test.ttl", format="turtle")
g.remove((None, OWL.imports, None))   # test.ttl imports filmkb.ttl, already loaded
for onto in list(g.subjects(RDF.type, OWL.Ontology)):
    if str(onto) != "http://example.org/filmkb":
        g.remove((onto, None, None))

schema = get_schema_names(g)

# 2. collect the facts that are stated in the data (to count the new ones later)
stated = rdflib.Graph()
for s, p, o in g:
    if is_ours(s) and s not in schema:
        if (p == RDF.type and is_ours(o)) or is_ours(p):
            if isinstance(o, Literal) or is_ours(o):
                stated.add((s, p, o))

# 3. owlready2 only finds individuals declared as owl:NamedIndividual,
#    our turtle files leave that out so we add it here
for s, p, o in list(g):
    if is_ours(s) and s not in schema and (p == RDF.type or is_ours(p)):
        g.add((s, RDF.type, OWL.NamedIndividual))
    if is_ours(o) and o not in schema and is_ours(p):
        g.add((o, RDF.type, OWL.NamedIndividual))

temp_file = os.path.join(tempfile.mkdtemp(), "merged.owl")
g.serialize(temp_file, format="xml")
world = World()
onto = world.get_ontology(Path(temp_file).as_uri()).load()

# 4. let HermiT reason
loaded = time.perf_counter()
with onto:
    sync_reasoner_hermit(world, infer_property_values=True, debug=0)
reasoned = time.perf_counter()

# 5. put everything HermiT knows about the individuals in a new graph
classes = [c for c in world.classes() if c.iri.startswith(NS)]
object_props = [p for p in world.object_properties() if p.iri.startswith(NS)]
data_props = [p for p in world.data_properties() if p.iri.startswith(NS)]

result = rdflib.Graph()
for ind in world.individuals():
    if not ind.iri.startswith(NS):
        continue
    subject = URIRef(ind.iri)

    # classes (stated, inferred and superclasses)
    for c in ind.INDIRECT_is_a:
        if isinstance(c, ThingClass) and c in classes:
            result.add((subject, RDF.type, URIRef(c.iri)))

    # object properties: direct values + INDIRECT_ values (sub-properties,
    # inverses, transitivity). we need both, because for a functional
    # property owlready2 only gives one INDIRECT_ value, and that can be
    # a class expression instead of the individual
    for prop in object_props:
        values = to_list(getattr(ind, prop.python_name, None))
        values += to_list(getattr(ind, "INDIRECT_" + prop.python_name, None))
        for value in values:
            if isinstance(value, Thing) and value.iri.startswith(NS):
                result.add((subject, URIRef(prop.iri), URIRef(value.iri)))

    # data properties (years and runtimes as xsd:int, like in test.ttl)
    for prop in data_props:
        for value in to_list(getattr(ind, prop.python_name, None)):
            if isinstance(value, int) and not isinstance(value, bool):
                result.add((subject, URIRef(prop.iri), Literal(value, datatype=XSD.int)))
            else:
                result.add((subject, URIRef(prop.iri), Literal(value)))
done = time.perf_counter()

# 6. save the file and print some numbers
result.bind("", NS)
result.serialize(COUPLING_DIR / "inferred.ttl", format="turtle")

new_facts = 0
for fact in result:
    if fact not in stated:
        new_facts += 1

print("stated facts in test.ttl:", len(stated))
print("facts after HermiT:      ", len(result), f" (+{new_facts} inferred)")
print("written to inferred.ttl")
print(f"timing: loading {loaded - start:.2f}s | HermiT {reasoned - loaded:.2f}s | writing {done - reasoned:.2f}s")