# proxy.py 2.4.10

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README shows a request without a User-Agent header; the release adds one unless no_ua=True is given.

## Where it comes from

this package: the default header is absent in 2.3.1 (read in its source, not run) and present in 2.4.0; it is deliberate (it has its own switch, no_ua)

## Proposed change

````text
README.md
+  >>> from proxy.common.utils import build_http_request
-  >>> build_http_request(b'GET', b'/')
+  >>> build_http_request(b'GET', b'/', no_ua=True)
   b'GET / HTTP/1.1\r\n\r\n'
-  >>> build_http_request(b'GET', b'/', conn_close=True)
+  >>> build_http_request(b'GET', b'/', conn_close=True, no_ua=True)
and the POST example
+  >>> from proxy.common.utils import bytes_
-          body=proxy.bytes_(json.dumps({'email': 'hello@world.com'})))
-      b'POST /form HTTP/1.1\r\nContent-type: application/json\r\n\r\n{"email": "hello@world.com"}'
+          body=bytes_(json.dumps({'email': 'hello@world.com'})), no_ua=True)
+      b'POST /form HTTP/1.1\r\nContent-type: application/json\r\nContent-Length: 28\r\n\r\n{"email": "hello@world.com"}'
````

## How it was checked

The examples were run with proxy.py 2.4.10 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for proxy.py in `rerun/full/checked.jsonl`.
