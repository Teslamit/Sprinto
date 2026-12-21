"""Held-out evaluation cases, written independently of the demo data the rules were built on.

Each list is split dev/test by a fixed rule (index % 3 == 2 -> test). Only dev failures are
looked at while fixing; test is scored at the end to check the fixes generalise.
"""

REPLIES = [
    # interested
    ("This looks interesting, tell me more about how it works.", "interested"),
    ("Good timing actually, we've been talking about compliance internally. Keen to hear more.", "interested"),
    ("Appreciate the note. We're open to exploring this.", "interested"),
    ("Yes, this is on our radar for next year's enterprise push. What would next steps look like", "interested"),
    ("Would love to see a demo at some point.", "interested"),
    ("Sounds useful. Loop in my colleague Rahul who runs security.", "interested"),
    # meeting_requested
    ("Sure, happy to chat. What does your calendar look like?", "meeting_requested"),
    ("Let's set up a call. Send over a few slots.", "meeting_requested"),
    ("Can we find 30 minutes next week?", "meeting_requested"),
    ("Grab some time on my calendar whenever works for you.", "meeting_requested"),
    ("Open to a quick call. What times work for you?", "meeting_requested"),
    ("Book something with me for next week please.", "meeting_requested"),
    # meeting_proposed
    ("How about Tuesday at 3pm IST?", "meeting_proposed"),
    ("I can do Wednesday 11:30am.", "meeting_proposed"),
    ("Thursday at 4 pm works for me.", "meeting_proposed"),
    ("Let's do Dec 22 at 10:30am.", "meeting_proposed"),
    ("Could we meet Monday at 2:30pm?", "meeting_proposed"),
    ("Free on 23rd Dec at 12pm if that suits.", "meeting_proposed"),
    # reschedule
    ("Something came up, can we reschedule our call?", "reschedule_requested"),
    ("Need to move our meeting, sorry. Does Friday 11am work instead?", "reschedule_requested"),
    ("Can we push the call to later in the week?", "reschedule_requested"),
    # objection
    ("We already use Vanta for this.", "objection"),
    ("Honestly we don't have budget for this in 2027.", "objection"),
    ("Our auditor handles everything, so I don't see the need.", "objection"),
    ("We're working with Drata already and happy with them.", "objection"),
    ("Not a priority for us this quarter.", "objection"),
    ("Timing isn't right, maybe revisit in six months.", "objection"),
    # product_question
    ("Does it support ISO 27001 as well as SOC 2?", "product_question"),
    ("What does pricing look like for a 40-person company?", "product_question"),
    ("Can Sprinto pull evidence from GitHub and Okta automatically?", "product_question"),
    ("How long does it usually take to get audit-ready?", "product_question"),
    ("Do you work with auditors in India or only the US?", "product_question"),
    ("Is there an API we can use?", "product_question"),
    # out of office
    ("I'm currently out of the office and will return on Jan 5.", "out_of_office"),
    ("Automatic reply: I am on annual leave until 2 January.", "out_of_office"),
    ("Thanks for your email. I'm travelling with no access to email until Monday.", "out_of_office"),
    ("OOO until the new year. For urgent matters contact ops@company.example", "out_of_office"),
    ("I am away from my desk until December 28th.", "out_of_office"),
    # not_interested
    ("No thanks.", "not_interested"),
    ("We'll pass.", "not_interested"),
    ("This isn't relevant to us.", "not_interested"),
    ("Not something we need, thanks for reaching out.", "not_interested"),
    ("Not interested at this time.", "not_interested"),
    ("Please don't follow up on this.", "not_interested"),
    # unsubscribe
    ("Unsubscribe", "unsubscribe"),
    ("Please take me off your mailing list.", "unsubscribe"),
    ("Stop emailing me.", "unsubscribe"),
    ("Remove my address from your database.", "unsubscribe"),
    ("Do not contact me again.", "unsubscribe"),
    ("I never signed up for this. Opt me out.", "unsubscribe"),
    # unclear
    ("?", "unclear"),
    ("Who is this?", "unclear"),
    ("Forwarding to the right person.", "unclear"),
    ("ok", "unclear"),
]

# (text, expected (weekday 0=Mon, hour, minute) or a date string "YYYY-MM-DD HH:MM", or None).
# Reference time: Friday 2026-12-18 10:00 IST.
TIMES = [
    ("How about Tuesday at 3pm IST?", "2026-12-22 15:00"),
    ("I can do Wednesday 11:30am.", "2026-12-23 11:30"),
    ("Thursday at 4 pm works for me.", "2026-12-24 16:00"),
    ("Let's do Dec 22 at 10:30am.", "2026-12-22 10:30"),
    ("Could we meet Monday at 2:30pm?", "2026-12-21 14:30"),
    ("Free on 23rd Dec at 12pm if that suits.", "2026-12-23 12:00"),
    ("Tomorrow at 11am?", "2026-12-19 11:00"),
    ("2026-12-29 15:00 works", "2026-12-29 15:00"),
    ("next Tuesday at 4pm", "2026-12-22 16:00"),
    ("Mon 21 Dec, 3:30 pm", "2026-12-21 15:30"),
    ("Wednesday at noon", "2026-12-23 12:00"),
    ("Thursday 3", None),
    ("Monday at 15:00", "2026-12-21 15:00"),
    ("December 30th at 11 am", "2026-12-30 11:00"),
    ("Tue 2pm", "2026-12-22 14:00"),
    ("Can we do 4pm on Wednesday?", "2026-12-23 16:00"),
    ("Jan 5 at 10am", "2027-01-05 10:00"),
    ("I'm free in the afternoon", None),
]

# Fictional companies for qualification. expected: qualified | disqualified | needs_review
COMPANIES = {
    "vaultwise.example": {
        "name": "Vaultwise", "expected": "qualified", "funding": "Series A", "frameworks": ["SOC 2"],
        "pages": {
            "/": ("Vaultwise - Expense management for remote teams",
                  "Vaultwise is a B2B SaaS spend management platform for distributed companies. Mid-market and enterprise "
                  "customers use Vaultwise to control cards and approvals. Book a demo."),
            "/security": ("Security | Vaultwise", "We are currently preparing for our first SOC 2 audit."),
            "/about": ("About", "Vaultwise raised an $18M Series A in 2026."),
        }},
    "kiteboard.example": {
        "name": "Kiteboard", "expected": "qualified", "funding": "Series B", "frameworks": ["ISO 27001", "GDPR"],
        "pages": {
            "/": ("Kiteboard | Collaborative whiteboard for product teams",
                  "Kiteboard is a cloud collaboration platform for product teams. Enterprise plan with SSO and SCIM. "
                  "Trusted by enterprise customers including Fortune 500 companies."),
            "/trust": ("Trust", "Kiteboard is GDPR compliant and pursuing ISO 27001 certification this year."),
            "/careers": ("Careers", "Open roles: Security Compliance Manager, Enterprise Account Executive (DACH)."),
            "/about": ("About", "We closed a $30M Series B and are expanding into Germany."),
        }},
    "snackbox.example": {
        "name": "Snackbox", "expected": "disqualified", "funding": "Seed", "frameworks": [],
        "pages": {
            "/": ("Snackbox - Healthy snacks delivered monthly",
                  "Snackbox delivers curated healthy snacks to your door every month. Subscribe for $19 per month. "
                  "Download our app to manage your box."),
            "/about": ("About", "Snackbox raised a $3M seed round."),
        }},
    "ironclad-logistics.example": {
        "name": "Ironclad Freight", "expected": "disqualified", "funding": None, "frameworks": [],
        "pages": {
            "/": ("Ironclad Freight | Trucking services",
                  "Ironclad Freight is a family-owned trucking company providing less-than-truckload shipping across "
                  "the Midwest. Call our dispatch team for a quote."),
        }},
    "medirelay.example": {
        "name": "MediRelay", "expected": "qualified", "funding": "Series A", "frameworks": ["HIPAA", "SOC 2"],
        "pages": {
            "/": ("MediRelay - Secure messaging API for healthcare",
                  "MediRelay is a HIPAA-compliant messaging API platform for digital health companies. "
                  "Developers integrate secure patient messaging in days. Enterprise health systems rely on MediRelay."),
            "/security": ("Security", "HIPAA compliant. SOC 2 Type II audit in progress."),
            "/careers": ("Careers", "Hiring a Head of Security and a Compliance Analyst."),
            "/about": ("About", "MediRelay raised a $12M Series A in 2026."),
        }},
    "gigantic-corp.example": {
        "name": "Gigantic Systems", "expected": "disqualified", "funding": "Series F", "frameworks": ["SOC 2", "ISO 27001", "PCI DSS"],
        "pages": {
            "/": ("Gigantic Systems - ERP for global enterprises",
                  "Gigantic Systems is the enterprise SaaS ERP used by 2,000 global enterprises."),
            "/security": ("Security", "We maintain SOC 2 Type II, ISO 27001, ISO 27701, FedRAMP and PCI DSS certifications, "
                                      "run by our 80-person global security and GRC team."),
            "/about": ("About", "Gigantic Systems raised a $400M Series F and is preparing to go public."),
        }},
    "pixelpress.example": {
        "name": "PixelPress", "expected": "disqualified", "funding": None, "frameworks": [],
        "pages": {
            "/": ("PixelPress - Digital marketing agency",
                  "PixelPress is a full-service digital marketing agency. We run SEO, paid social and content campaigns for "
                  "our clients. Get a free consultation."),
        }},
    "stealthco.example": {
        "name": "Stealthco", "expected": "needs_review", "funding": None, "frameworks": [],
        "pages": {
            "/": ("Stealthco", "Something new is coming. Join the list."),
        }},
    "rampart.example": {
        "name": "Rampart HR", "expected": "qualified", "funding": "Series B", "frameworks": ["SOC 2", "ISO 27001"],
        "pages": {
            "/": ("Rampart HR | HR platform for scaling companies",
                  "Rampart is an all-in-one HR and payroll software platform for companies with 50 to 2,000 employees. "
                  "Enterprise customers in the US and UK."),
            "/security": ("Security", "Rampart is SOC 2 Type II certified. ISO 27001 certification expected Q3."),
            "/careers": ("Careers", "Open roles: GRC Lead, Senior Platform Engineer, Sales Director - UK."),
            "/about": ("About", "Rampart raised a $45M Series B in 2026 to expand into the UK."),
        }},
    "devkit.example": {
        "name": "Devkit", "expected": "qualified", "funding": "Series A", "frameworks": [],
        "pages": {
            "/": ("Devkit - CI/CD for mobile teams",
                  "Devkit is a CI/CD platform for mobile engineering teams. Usage-based pricing with a free tier. "
                  "Enterprise plan with SSO, audit logs and dedicated support. Used by enterprise customers."),
            "/careers": ("Careers", "We're hiring our first security engineer and an enterprise AE."),
            "/about": ("About", "Devkit raised a $10M Series A."),
        }},
}
