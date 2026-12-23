"""What Sprinto solves and how it works, in one place: the website shows it, and scripts/process_picture.py draws it for the README."""

PROBLEMS = [  # (the problem, what makes it hard, the solution, how)
    ("Finding companies is slow", "The signs that a company needs compliance are spread over news, websites and job pages.",
     "It finds and scores them", "Sprinto reads those sources and gives every company points for six rules you can change."),
    ("Emails feel generic", "Writing something personal to the right person takes research that rarely gets done.",
     "It writes from facts", "It picks the person who owns compliance and uses only facts it found, each with its link."),
    ("AI that sends by itself is risky", "One wrong claim, or one email to somebody who opted out, harms your name.",
     "You approve every email", "Nothing leaves without your click, and an opt-out always stops the emails."),
    ("Replies get lost", "Answers, meeting times and CRM notes live in different places.",
     "It carries on to the call", "It reads the reply, writes an answer with free times, books the call and updates the CRM."),
]

STAGES = [  # (stage, [(step, what happens, who does it)])
    ("Find the companies", [("Find companies", "From funding news or your own list", "agent"),
                            ("Read the website", "Up to five public pages, facts with links", "agent"),
                            ("Score the fit", "Six rules, 100 points. The top 3 go on", "agent")]),
    ("Write the first email", [("Find the person", "The best contact, scored out of 100", "agent"),
                               ("Write the email", "Short, and only from facts it found", "agent"),
                               ("You approve", "Read it, change it, then send", "you")]),
    ("Handle the reply", [("Send", "Exactly the text you approved", "agent"),
                          ("Read the reply", "Interested, a question or an opt-out", "agent"),
                          ("Write the answer", "With free times from your calendar", "agent")]),
    ("Book the call", [("You approve", "Nothing is sent without your click", "you"),
                       ("Book the call", "30 minutes, with a calendar invitation", "agent"),
                       ("Update the CRM", "Company, person, emails and meeting", "agent")]),
]
LEARN = ("Learn", "Your edits become rules, so the next drafts are better")
