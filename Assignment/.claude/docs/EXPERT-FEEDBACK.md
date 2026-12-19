# DIALOG

## JC TAKE

It’s a purposefully contrived exercise so I wouldn’t worry about the python part of it.  I imagine they’re more interested in design decisions, thread safety, arbitrary code execution, and error handling which you would have covered no matter the language

## JR TAKE

I think the approach is solid sir. I am really curious about how the code will be submitted and how you know who the submitter is?  Like I could make your bots looks slow by overwriting them with shitty code or just some sleeps in the code.

Also, I may have missed it - but logging might be good.

Don't forget to mention observability and security, those are really important for backend services and running user submitted code is sus. Definitely bring that up, it should be a red flag in "real life".
[9:27 PM]Like python 3 source is utf8. "Byte sandwiches" are a thing. Read bytes, decode, treat as strings, encode to bytes, and write bytes to preserve proper encoding. (edited) 
[9:30 PM]Using subprocesses is probably good here, because sorting is generally CPU intensive and async code won't help here. There is one interpreter lock per python process (threads would actually make it slower with more CPU cores).
[9:31 PM]I think your approach is good, but the problem itself is super risky.