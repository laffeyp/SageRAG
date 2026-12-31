"""Build the held-out question set (sprint 022): the committed, reproducible
source of eval/questions-writing-focus.json and eval/questions-sw-arch.json.

Run from the repo: `python eval/build_questions.py`. It reads the built packs
and writes the two question files; check_questions.py then validates them. This
script is the provenance of the eval set and lives in the tree, not in scratch.


Two kinds of in-corpus entry, both grounded in the book's extracted text pulled
before any retrieval:
  - explicit: (alias, answer_phrase, question) -- a verbatim span chosen by hand.
  - term:     (alias, term, question) -- the generator derives answer_phrase as a
              window from a single RAW line of a chunk containing `term`, so a
              newline in the extraction can never break the harness's substring
              match. A term that cannot be located is dropped with a warning.
The question is always a paraphrase that does not contain the phrase;
check_questions.py enforces that against the packs.
"""
import json
import sqlite3
import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ))

from sagerag.packs.registry import pack_dir  # noqa: E402

OUT = PROJ / "eval"

WF = {"eos": "elements-of-style.txt", "ke": "kings-english.txt", "oaw": "on-the-art-of-writing.txt"}
SA = {
    "ca": "Clean Architecture A Craftsman Guide to Software Structure and Design.pdf",
    "gof": "Design Patterns Elements of Reusable Object-Oriented Software.pdf",
    "ddd": "Domain Driven Design.pdf",
    "eip": "Enterprise Integration Patterns - Designing, Building And Deploying Messaging.pdf",
    "hf": "Head First Design Patterns.pdf",
    "poeaa": "Patterns of Enterprise Application Architecture.pdf",
    "ref": "Refactoring Improving The Design Of Existing Code.pdf",
    "rel": "Release It! Design and Deploy Production-Ready Software.pdf",
    "bm": "Building Microservices.pdf",
    "sap": "Software Architecture Patterns.pdf",
}


def raw_chunks(pack, doc):
    con = sqlite3.connect(pack_dir(PROJ / "packs", pack) / "pack.db")
    rows = con.execute(
        "select ch.text from chunks ch join sources s on ch.source_id=s.id where s.rel_path=?",
        (doc,),
    ).fetchall()
    con.close()
    return [r[0] or "" for r in rows]


def derive(chunks, term):
    tl = term.lower()
    for t in chunks:
        low = t.lower()
        i = low.find(tl)
        if i < 0:
            continue
        ls = t.rfind("\n", 0, i) + 1
        le = t.find("\n", i)
        le = len(t) if le < 0 else le
        line = t[ls:le]
        pos = line.lower().find(tl)
        a = max(0, pos - 55)
        b = min(len(line), pos + len(term) + 55)
        if a > 0:
            sp = line.find(" ", a)
            if sp != -1 and sp < pos:
                a = sp + 1
        if b < len(line):
            sp = line.rfind(" ", pos + len(term), b)
            if sp != -1 and sp > pos + len(term):
                b = sp
        return line[a:b].strip()
    return None


writing = [
    ("eos", "omit needless words", "How can I make my prose more concise?"),
    ("eos", "use the active voice", "Which voice makes writing more direct and vigorous?"),
    ("eos", "put statements in positive form", "Should I say what a thing is rather than what it is not?"),
    ("eos", "definite, specific, concrete", "What sort of language is most vivid: the vague and general, or the particular?"),
    ("eos", "possessive singular", "How do I form the possessive of a name that ends in s, like Charles?"),
    ("eos", "Express co-ordinate ideas in similar form", "How should ideas of equal grammatical weight be written?"),
    ("eos", "Avoid a succession of loose sentences", "What fault comes from stringing clause after clause joined by 'and' or 'which'?"),
    ("eos", "Vigorous writing is concise", "What does Strunk say about brevity and force in a sentence?"),
    ("eos", "Make definite assertions", "What should replace tame, colorless, non-committal language?"),
    ("ke", "Prefer the familiar word to the far-fetched", "When choosing vocabulary, should a writer reach for an everyday word or an exotic one?"),
    ("ke", "Prefer the single word", "Is one plain word better than a roundabout phrase?"),
    ("ke", "Prefer the Saxon word to the Romance", "Between a word of Latin descent and one of Anglo-Saxon descent, which does Fowler recommend?"),
    ("ke", "Prefer the concrete word", "Should a writer favor abstract expressions or concrete ones?"),
    ("ke", "elegant variation", "What does Fowler name the clumsy habit of swapping synonyms only to avoid repeating a word?"),
    ("ke", "The split infinitive is an ugly thing", "What is Fowler's verdict on placing an adverb between 'to' and its verb?"),
    ("ke", "false scent", "What term describes a sentence that leads the reader into the wrong reading before correcting itself?"),
    ("ke", "possible malaprops", "What does The King's English call words used mistakenly in place of similar-sounding ones?"),
    ("oaw", "Murder your darlings", "What does Quiller-Couch tell a writer to do with a cherished passage that does not serve the work?"),
    ("oaw", "the active verb and the concrete noun", "What does Quiller-Couch call the touchstone of a masculine style?"),
    ("oaw", "the Style is the Man", "What phrase does Quiller-Couch use to bind a writer's character to their prose?"),
    ("oaw", "If your language be Jargon", "What does Quiller-Couch say your use of empty, abstract language reveals about your mind?"),
]
writing_terms = [
    ("eos", "participial phrase at the beginning", "If a sentence opens with an -ing phrase, what must that phrase describe?"),
    ("oaw", "first aim of speech is to be understood", "What does Quiller-Couch say speech must do before all else?"),
    ("eos", "Keep related words together", "How should a writer arrange words that belong to one another in a sentence?"),
    ("oaw", "the capital difficulty of Prose", "What does Quiller-Couch promise to examine in prose writing?"),
]
writing_out = [
    "How does a B-tree store data on disk?",
    "What is a Kubernetes pod and how is it scheduled?",
    "How do I bake sourdough bread with a ripe starter?",
    "What is the circuit breaker pattern in distributed systems?",
    "How do I change the oil in a car engine?",
    "What were the main causes of the French Revolution?",
]

sw = [
    ("ca", "separation of actors based on the Single Responsibility Principle", "Which SOLID principle does Clean Architecture tie to separating code by the actors it serves?"),
    ("ca", "The Open-Closed Principle (OCP) was coined in 1988 by Bertrand Meyer", "Who originated the principle that software should be open for extension but closed for modification, and when?"),
    ("ca", "Barbara Liskov's famous definition of subtypes", "Which principle governs when one type may stand in for another without breaking a program?"),
    ("ca", "The Interface Segregation Principle (ISP)", "Which principle warns against forcing a client to depend on methods it does not use?"),
    ("ca", "the direction of the dependencies following the Dependency Inversion Principle", "Which principle says high-level policy and low-level detail should both depend on abstractions?"),
    ("ca", "dependency that violates the Dependency Rule", "In the clean-architecture circles, which way must all source-code dependencies point?"),
    ("ca", "Stable Dependencies Principle", "Which component principle says you should depend in the direction of greater stability?"),
    ("ca", "The Stable Abstractions Principle (SAP) sets up a relationship between stability and abstractness", "Which principle ties how stable a component is to how abstract it ought to be?"),
    ("ca", "it becomes the Common Closure Principle", "Which component-cohesion principle gathers classes that change for the same reasons?"),
    ("ca", "the Common Reuse Principle", "Which component principle warns against depending on a component when you need only part of it?"),
    ("ca", "the Acyclic Dependencies Principle (ADP)", "Which principle forbids cycles in the component dependency graph?"),
    ("ca", "the testable behaviors that were stripped out of the humble object", "Which pattern separates hard-to-test behavior from easy-to-test behavior at a boundary?"),
    ("ca", "the database is a detail", "In Clean Architecture, how does Uncle Bob classify the choice of database relative to the architecture?"),
    ("ca", "delivered over the web is a detail", "How does Clean Architecture regard the fact that an application reaches users through a browser?"),
    ("gof", "Program to an interface, not an implementation", "What is the first principle of reusable design the Gang of Four state about coding against types?"),
    ("gof", "Favor object composition over class inheritance", "What do the Gang of Four say to prefer over subclassing for reuse?"),
    ("gof", "Composite lets clients treat individual objects and compositions of objects uniformly", "Which pattern lets client code treat a single object and a group of objects the same way?"),
    ("gof", "defines a family of algorithms, encapsulates each one, and makes them interchangeable", "Which pattern wraps a family of interchangeable algorithms behind one interface?"),
    ("gof", "Factory Method lets a class defer instantiation to subclasses", "Which creational pattern lets subclasses decide which concrete class to create?"),
    ("gof", "a proxy acts as a convenient surrogate or placeholder for another object", "Which pattern provides a stand-in that controls access to another object?"),
    ("gof", "Represent an operation to be performed on the elements of an object structure", "Which pattern adds an operation over a set of objects without changing their classes?"),
    ("gof", "Encapsulate a request as an object", "Which pattern turns a request into an object so it can be queued, logged, or undone?"),
    ("gof", "Convert the interface of a class into another interface clients expect", "Which pattern makes an existing class work through an interface it was not built for?"),
    ("gof", "a mediator encapsulates protocols", "Which pattern centralizes how a set of objects interact so they need not refer to each other?"),
    ("gof", "creates and returns a memento", "Which pattern captures an object's internal state so it can be restored later?"),
    ("ddd", "model integrity within a single BOUNDED CONTEXT", "What does DDD call the explicit boundary within which one model applies?"),
    ("ddd", "CONFORMIST or ANTICORRUPTION LAYER", "What does DDD call the translation layer that shields your model from a foreign system's model?"),
    ("ddd", "The AGGREGATE imposes an ownership", "Which DDD pattern clusters objects under a single root with one consistency boundary?"),
    ("ddd", "always to draw the CONTEXT MAP", "What does DDD call the document that shows how bounded contexts relate?"),
    ("ddd", "SHARED KERNEL is difficult", "What does DDD call a shared subset of the model two teams agree to keep in step?"),
    ("ddd", "a supple design contributes to the refinement of the model", "What term does Evans use for a design that is easy to change and reason about?"),
    ("ddd", "A SPECIFICATION states a constraint on the state of another object", "Which DDD pattern packages a business rule as an object you can test candidates against?"),
    ("ddd", "SIDE-EFFECT-FREE FUNCTIONS", "What does DDD call operations that return a result without changing any state?"),
    ("ddd", "The CONCEPTUAL CONTOURS emerge as the code is adapted", "What does DDD call the natural divisions in a domain that a supple design follows?"),
    ("ddd", "no different than the CORE DOMAIN", "What does DDD call the part of the model that carries the most business value?"),
    ("ddd", "your model is a CONFORMIST", "What does DDD call a downstream team that adopts the upstream model wholesale?"),
    ("ddd", "Choose MODULES that tell the story of the system", "What does Evans say should guide how a model is carved into packages?"),
    ("ddd", "Taking SEPARATE WAYS", "What does DDD call the choice to drop integration between two contexts entirely?"),
    ("eip", "channel where expired messages are routed", "In messaging, where does a system send a message it cannot deliver or that has expired?"),
    ("eip", "the Content-Based Router pattern", "Which pattern routes a message to a destination chosen from the message's own content?"),
    ("eip", "a special case of the Message Translator", "Which pattern converts a message from one data format to another between systems?"),
    ("eip", "reliable by using Guaranteed Delivery", "Which pattern makes sure a message survives a crash and is delivered even if a party fails?"),
    ("eip", "use the same Canonical Data Model", "Which pattern cuts coupling among many applications by defining one shared data format?"),
    ("eip", "an Idempotent Receiver that correctly detects and handles duplicate messages", "Which pattern lets a receiver safely process the same message more than once?"),
    ("eip", "the messages that the Splitter created", "Which pattern breaks one message holding many items into separate messages?"),
    ("eip", "uses an Aggregator to collect the responses", "Which pattern collects related messages and combines them into one?"),
    ("eip", "The processors act as Competing Consumers", "Which pattern lets several consumers share a channel so each message goes to exactly one?"),
    ("eip", "contain a Return Address that indicates where to send the reply", "What does a request message carry so the replier knows where to send its answer?"),
    ("eip", "all destinations in the recipient list", "Which router sends a message to a computed set of recipients?"),
    ("eip", "The Routing Slip is most useful", "Which pattern attaches a list of steps to a message so it visits each in turn?"),
    ("eip", "store the correlation identifiers", "What does a reply carry so the requestor can match it to its original request?"),
    ("eip", "a Message Filter inside the messaging infrastructure", "Which pattern discards messages that fail a criterion and passes the rest?"),
    ("eip", "A Message Bus requires that all of the applications", "Which pattern is a shared backbone letting many applications talk through a common interface?"),
    ("eip", "collaboration by the Request-Reply", "Which messaging pattern pairs a request message with a reply on a return channel?"),
    ("poeaa", "found in the identity map", "Which pattern ensures each object loads only once by keeping loaded objects in a map?"),
    ("poeaa", "a problem with Lazy Load", "Which pattern delays loading an object's data until it is actually needed?"),
    ("poeaa", "locate the Data Mapper", "Which pattern moves data between objects and the database while keeping them ignorant of each other?"),
    ("poeaa", "pull the SQL away from the domain logic", "Which pattern gives one object that handles all the SQL for an entire table?"),
    ("poeaa", "Service Layer abstractions to group related operations", "Which pattern defines an application's boundary with a set of coarse operations?"),
    ("poeaa", "implementing Optimistic Offline Lock", "Which concurrency pattern detects a conflict only at commit time by checking a version?"),
    ("poeaa", "coupling from the Domain Model to other layers", "Which pattern is an object model of the domain holding both data and behavior?"),
    ("poeaa", "The Front Controller is a more complicated design", "Which web pattern funnels all requests through a single handler object?"),
    ("poeaa", "the best bet is a Registry", "Which pattern is a well-known object others use to find common objects and services?"),
    ("poeaa", "Transform View in any language", "Which view pattern processes domain data element by element to produce HTML?"),
    ("poeaa", "use Separated Interface to define an interface in one package", "Which pattern defines an interface apart from its implementation to control dependencies?"),
    ("poeaa", "using Coarse-Grained Locks", "Which pattern locks a group of related objects with a single lock?"),
    ("poeaa", "a suitable Layer Supertype", "Which pattern is a common superclass for all the types in one layer?"),
    ("poeaa", "an override for the special cases", "Which pattern supplies a subclass handling a special case so callers avoid extra checks?"),
    ("ref", "Extract Method, which takes a clump of code and turns it into its own method", "Which refactoring turns a fragment of code into a named method?"),
    ("ref", "cases of feature envy", "What smell describes a method more interested in another class's data than its own?"),
    ("ref", "use Replace Conditional with Polymorphism", "Which refactoring moves each branch of a type-based conditional into an overriding method?"),
    ("ref", "the path to damnation by way of duplicated code", "What does Fowler call the number-one smell to hunt down and remove?"),
    ("ref", "a civilizing dose of Introduce Parameter Object", "Which refactoring gathers parameters that travel together into one object?"),
    ("ref", "writing self-testing code", "What practice does Fowler say every programmer would benefit from, though it is not the book's focus?"),
    ("ref", "eliminate temporary variables with Replace Temp with Query", "Which refactoring replaces a local variable holding an expression with a method?"),
    ("ref", "use Move Method and Move Field", "Which refactoring relocates a function to the class that uses it most?"),
    ("ref", "Decompose Conditional, which entails breaking a conditional into pieces", "Which refactoring extracts the condition and branches of a complex if into methods?"),
    ("ref", "hide this fact with Hide Delegate", "Which refactoring stops a client from navigating through one object to reach another?"),
    ("ref", "a special case of shotgun surgery", "What smell is it when one change forces many small edits scattered across classes?"),
    ("ref", "Divergent change occurs when one class is commonly changed in different ways", "What smell is it when a single class changes for many unrelated reasons?"),
    ("ref", "often involve data clumps", "What smell describes the same few data items appearing together in many places?"),
    ("ref", "Speculative generality can be spotted", "What smell is it when code is made flexible for a future that never arrives?"),
    ("ref", "use Extract Class", "Which refactoring splits one class doing two jobs into two classes?"),
    ("ref", "use Introduce Null Object", "Which refactoring replaces repeated null checks with an object that does nothing?"),
    ("ref", "just a middle man", "What smell is it when a class does little but delegate its work to another?"),
    ("ref", "use Remove Middle Man", "Which refactoring deletes a delegating class so clients talk to the real object?"),
    ("ref", "use Encapsulate Collection", "Which refactoring returns a read-only view of a collection and adds explicit add and remove methods?"),
    ("ref", "use Pull Up Method", "Which refactoring moves an identical method from subclasses into their superclass?"),
    ("rel", "the next call to the circuit breaker", "Which stability pattern trips after repeated failures and stops calling a failing service for a time?"),
    ("rel", "The Bulkheads pattern partitions capacity to preserve partial functionality", "Which stability pattern isolates parts of a system so one failure cannot sink the whole?"),
    ("rel", "steady state helps avoid", "Which pattern says a system should run a long time without manual cleanup of logs or data?"),
    ("rel", "be sure to apply Fail Fast", "Which pattern checks resources up front and rejects a doomed request at once rather than blocking?"),
    ("rel", "do not perform Handshaking", "Which technique lets a server signal a client to back off when it is overloaded?"),
    ("rel", "The test harness should act like a little hacker", "What does Release It say to build so you can simulate nasty network and integration failures?"),
    ("rel", "go down in a cascading failure", "What do you call a failure in one layer that brings down the layers depending on it?"),
    ("rel", "becoming Blocked Threads", "What antipattern occurs when all request-handling threads get stuck waiting on a resource?"),
    ("rel", "Slow responses tend to propagate upward", "Which antipattern is worse than an outright failure because it ties up the caller's resources?"),
    ("rel", "Unbounded result sets are a common cause of slow responses", "What antipattern comes from a query returning far more rows than expected?"),
    ("rel", "scaling effects will bite you", "What antipattern appears when something that worked for a few nodes breaks at many?"),
    ("rel", "connection pools, like all resource pools", "What resource, used well, lifts capacity by reusing expensive database connections?"),
    ("rel", "because of Chain Reactions", "What antipattern is it when one server's death adds load and kills its peers one by one?"),
    ("rel", "recovery-oriented computing", "What approach assumes failures will happen and aims to restart components fast?"),
    ("hf", "favor composition over inheritance", "Which principle does Head First state after the duck-simulator example about building behavior?"),
    ("hf", "The Observer Pattern defines a one-to-many relationship between a set of objects", "Which pattern does Head First teach with the weather-station example notifying many displays?"),
    ("hf", "The Decorator Pattern involves a set of decorator classes that are used to wrap concrete components", "Which pattern does Head First teach with the coffee-and-condiments example that wraps objects?"),
    ("hf", "Encapsulate what varies", "Which OO principle does Head First state about separating the parts of code that change?"),
    ("hf", "When two objects are loosely coupled, they can interact, but have very little knowledge of each other", "How does Head First describe two objects that work together while barely knowing each other?"),
    ("hf", "take the Strategy Pattern just a little further", "Which pattern does Head First introduce first, with ducks whose fly and quack behaviors are swappable?"),
    ("hf", "the Factory Method pattern, which is a creational design pattern", "Which pattern does Head First teach with the pizza-store example, letting subclasses pick the product?"),
    ("bm", "Microservices are small, autonomous services that work together", "How does Sam Newman define microservices in one sentence?"),
    ("bm", "fashioned around bounded contexts", "What domain concept does Building Microservices say service boundaries should follow?"),
    ("bm", "using consumer-driven contracts", "Which kind of test lets a consumer state its expectations of a service so breakage is caught early?"),
    ("bm", "with a strangler you capture and intercept calls to the old system", "Which migration pattern gradually replaces a legacy system by intercepting its calls?"),
    ("bm", "Strong cohesion and loose coupling", "Which two properties does Newman say shared-database integration destroys?"),
    ("bm", "event-based collaboration", "Which style of service interaction does Newman set against request-response orchestration?"),
    ("sap", "clean separation of concerns", "What quality does the layered pattern provide by giving each layer one responsibility?"),
    ("sap", "layers of isolation", "What concept in the layered pattern means a change in one layer does not ripple to others?"),
    ("sap", "The event-driven architecture pattern consists of two main topologies, the mediator and the broker", "Which architecture pattern comes in a mediator form and a broker form?"),
    ("sap", "the architecture sinkhole anti-pattern", "What anti-pattern is it when requests pass through layers that only forward them?"),
    ("sap", "the plug-in is accessed through SOAP", "In the microkernel pattern, how might a plug-in component reach the core system?"),
]
sw_terms = [
    ("ddd", "UBIQUITOUS LANGUAGE", "What does Evans call the shared, rigorous language developers and domain experts build together?"),
    ("ddd", "VALUE OBJECT", "What does DDD call an object defined only by its attributes, with no identity of its own?"),
    ("ddd", "PUBLISHED LANGUAGE", "What does DDD call a documented shared language used for integration between contexts?"),
    ("ddd", "INTENTION-REVEALING", "What does DDD call an interface named so its effect is plain without reading the code?"),
    ("ddd", "CLOSURE OF OPERATIONS", "What DDD term describes an operation whose return type matches its argument type?"),
    ("ddd", "Generic Subdomain", "What does DDD call a needed but non-core subdomain, such as money or time zones?"),
    ("ddd", "Segregated Core", "Which DDD refactoring pulls the most valuable model elements into their own module?"),
    ("ddd", "CUSTOMER/SUPPLIER", "What does DDD call the relationship where a downstream team's needs enter an upstream team's plan?"),
    ("ddd", "declarative design", "What does DDD call a style where you state what you want and the framework produces behavior?"),
    ("ddd", "a bounded context provides a service to other bounded contexts", "Which DDD integration pattern publishes a context's functionality as a protocol for others?"),
    ("ddd", "REPOSITORY", "Which DDD pattern gives a collection-like interface for fetching aggregates from storage?"),
    ("gof", "the Bridge pattern", "Which pattern decouples an abstraction from its implementation so the two vary independently?"),
    ("gof", "the Prototype pattern", "Which creational pattern makes new objects by cloning an existing instance?"),
    ("gof", "Builder", "Which creational pattern separates constructing a complex object from its representation?"),
    ("gof", "Iterator", "Which pattern provides sequential access to a collection without exposing its internals?"),
    ("gof", "Template Method", "Which pattern defines the skeleton of an algorithm and defers some steps to subclasses?"),
    ("gof", "Abstract Factory", "Which pattern gives an interface for creating families of related objects?"),
    ("gof", "Flyweight", "Which pattern shares many fine-grained objects to save memory?"),
    ("gof", "communicate with the subsystem through the interface of the abstract Facade", "Which pattern offers a single simplified entry point to a complex subsystem?"),
    ("eip", "Publish-Subscribe Channel", "Which channel delivers a copy of each message to every interested receiver?"),
    ("eip", "Datatype Channel is the principle that all of the data on a channel", "Which pattern keeps a single channel carrying only one type of message?"),
    ("eip", "see Resequencer", "Which pattern restores the correct order of messages that arrived out of sequence?"),
    ("eip", "a Process Manager results in a so-called hub-and-spoke", "Which pattern coordinates a multi-step message flow from a central point?"),
    ("eip", "Wire Tap", "Which pattern copies every message on a channel to a second channel for inspection?"),
    ("eip", "Message Store", "Which pattern keeps a copy of message data for later reporting without disturbing the flow?"),
    ("eip", "part of the Control Bus", "Which pattern provides a separate channel to monitor and manage a messaging system?"),
    ("eip", "point-to-point communication", "Which channel ensures exactly one receiver consumes each message?"),
    ("eip", "specialized Message Endpoint", "What does EIP call the code connecting an application to a messaging channel?"),
    ("poeaa", "If you don't have a Unit of Work", "Which pattern tracks objects changed in a transaction and coordinates writing them out?"),
    ("poeaa", "Active Record", "Which pattern puts database methods on a domain object that wraps a single table row?"),
    ("poeaa", "acquire the Pessimistic Offline Lock", "Which concurrency pattern prevents conflict by locking data for the whole transaction?"),
    ("poeaa", "combines the Page Controller", "Which web pattern uses one handler object per page or action?"),
    ("poeaa", "the same Record Set", "Which pattern is an in-memory representation of tabular data, like a query result?"),
    ("poeaa", "Row Data Gateway", "Which pattern is an object acting as a gateway to a single record in a data source?"),
    ("poeaa", "Application Controller", "Which pattern centralizes screen navigation and the flow of an application?"),
    ("poeaa", "a Template View", "Which view pattern renders a page by embedding markers in the HTML itself?"),
    ("poeaa", "the Data Transfer Object", "Which pattern carries data across a remote boundary to cut the number of calls?"),
    ("poeaa", "form a Repository", "Which PoEAA pattern hides the database behind a collection-like interface for the domain?"),
    ("ref", "Inline Method is when you have a group of methods", "Which refactoring replaces a call with the method body when the body is as clear as its name?"),
    ("ref", "You see message chains", "What smell is a long run of getThis().getThat().getOther() calls?"),
    ("ref", "long method that uses local variables", "What smell is a routine so long it is hard to follow and reuse?"),
    ("ref", "Long parameter lists", "What smell is a method that takes too many arguments?"),
    ("rel", "Integration Points", "What does Release It call calls to other systems, a leading source of instability?"),
    ("rel", "Stability Antipatterns", "What does Release It call the recurring patterns of failure that threaten uptime?"),
    ("rel", "The Timeouts pattern", "Which pattern puts a time limit on every call to an integration point?"),
    ("rel", "Decoupling Middleware", "Which pattern uses messaging to break the tight link between caller and callee?"),
    ("sap", "microkernel architecture", "Which pattern pairs a minimal core with plug-in modules?"),
    ("sap", "microservices architecture", "Which pattern builds an application from small, separately deployed services?"),
    ("sap", "space-based architecture", "Which pattern removes the central-database bottleneck using replicated in-memory data grids?"),
    ("ca", "Screaming Architecture", "What does Clean Architecture say a good directory structure should shout about a system?"),
    ("gof", "Chain of Responsibility", "Which pattern passes a request along a line of handlers until one handles it?"),
    ("gof", "the Singleton pattern", "Which pattern ensures a class has just one instance with a global point of access?"),
    ("ddd", "Standalone Classes", "What does DDD call a class with no dependencies, easiest to understand and test in isolation?"),
    ("eip", "Invalid Message Channel", "Where does a receiver put a message it cannot process because it is malformed?"),
    ("sap", "Broker topology", "In event-driven architecture, which topology chains events between processors with no central orchestrator?"),
    ("sap", "Mediator topology", "In event-driven architecture, which topology uses a central component to orchestrate the steps of an event?"),
]
sw_out = [
    "How do I poach an egg so the white stays together?",
    "What is the meter of a Shakespearean sonnet?",
    "What exercises build grip strength for rock climbing?",
    "How does photosynthesis convert light into chemical energy?",
    "What is the best way to prune an apple tree in winter?",
    "Who painted the ceiling of the Sistine Chapel?",
]


def build(pack, amap, explicit, terms, out_qs, note):
    qs, dropped = [], []
    chunk_cache = {}
    for alias, phrase, q in explicit:
        qs.append({"question": q, "answer_doc": amap[alias], "answer_phrase": phrase, "in_corpus": True})
    for alias, term, q in terms:
        doc = amap[alias]
        if doc not in chunk_cache:
            chunk_cache[doc] = raw_chunks(pack, doc)
        phrase = derive(chunk_cache[doc], term)
        if not phrase:
            dropped.append((alias, term))
            continue
        qs.append({"question": q, "answer_doc": doc, "answer_phrase": phrase, "in_corpus": True})
    for q in out_qs:
        qs.append({"question": q, "answer_doc": None, "answer_phrase": None, "in_corpus": False})
    return {"_note": note, "pack": pack, "questions": qs}, dropped


wf_note = ("Held-out set for the writing-focus pack (Strunk, Fowler, Quiller-Couch). Each in-corpus "
           "phrase is a verbatim span of its book's extracted text, confirmed present before any "
           "retrieval; the question is a paraphrase that does not contain the phrase. "
           "Out-of-corpus questions calibrate refusal.")
sa_note = ("Held-out set for the sw-arch pack (ten architecture and design books). Each in-corpus "
           "phrase is a verbatim span of its book's extracted text, confirmed present before any "
           "retrieval; the question is a paraphrase that does not contain the phrase. "
           "Out-of-corpus questions calibrate refusal.")

wf_doc, wf_drop = build("writing-focus", WF, writing, writing_terms, writing_out, wf_note)
sa_doc, sa_drop = build("sw-arch", SA, sw, sw_terms, sw_out, sa_note)
(OUT / "questions-writing-focus.json").write_text(json.dumps(wf_doc, indent=2) + "\n", encoding="utf-8")
(OUT / "questions-sw-arch.json").write_text(json.dumps(sa_doc, indent=2) + "\n", encoding="utf-8")

wf_in = sum(1 for q in wf_doc["questions"] if q["in_corpus"])
sa_in = sum(1 for q in sa_doc["questions"] if q["in_corpus"])
print("writing-focus in_corpus:", wf_in, "dropped-terms:", wf_drop)
print("sw-arch in_corpus:", sa_in, "dropped-terms:", sa_drop)
print("TOTAL in_corpus:", wf_in + sa_in)
