# mendeleev 1.4.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The electronegativity page gives Si 0.0002824 (Allred-Rochow), 0.18099 (Cottrell-Sutton) and 0.032759 (Gordy); the release gives 0.0003084, 0.18915 and 0.035776.

## Where it comes from

this package: 0.6.1 and earlier call self.zeff(alle=True) in tables.py, 0.7.0 (2021-03) and later call self.zeff() in models.py; still so on the default branch

## Proposed change

````text
mendeleev/models.py
-        return allred_rochow(self.zeff(), getattr(self, radius))
+        return allred_rochow(self.zeff(alle=True), getattr(self, radius))
-        return cottrell_sutton(self.zeff(), getattr(self, radius))
+        return cottrell_sutton(self.zeff(alle=True), getattr(self, radius))
-        return gordy(self.zeff(), getattr(self, radius))
+        return gordy(self.zeff(alle=True), getattr(self, radius))
mendeleev/fetch.py (fetch_electronegativities)
-    df.loc[:, "zeff"] = [e.zeff() for e in elems]
+    df.loc[:, "zeff"] = [e.zeff(alle=True) for e in elems]
````

## How it was checked

The examples were run with mendeleev 1.4.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for mendeleev in `rerun/full/checked.jsonl`.
