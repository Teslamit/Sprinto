"""Demo dataset: ten fictional SaaS companies on reserved `.example` domains.

Everything here is fictional and labelled as demo data in the UI. The research
agent reads these pages through the same web adapter it uses for live sites,
so the full pipeline (extraction, qualification, drafting) runs for real on
them; only the page source is canned.
"""
from __future__ import annotations

DEMO_TLD = ".example"


def is_demo_domain(domain: str) -> bool:
    return domain.endswith(DEMO_TLD)


# domain -> {name, pages: {path: (title, text)}, contacts: [...]}
COMPANIES: dict[str, dict] = {
    "ledgerloop.example": {
        "name": "LedgerLoop",
        "pages": {
            "/": ("LedgerLoop | Close the books in days, not weeks",
                  "LedgerLoop is the financial close platform for finance teams at fast-growing companies. "
                  "Automate reconciliations, accruals and reporting in one cloud workspace. "
                  "Trusted by 400+ finance teams including enterprise customers like Northbeam Retail and Halcyon Bank. "
                  "Book a demo with our sales team."),
            "/pricing": ("Pricing - LedgerLoop",
                         "Plans for every finance team. Growth: $49 per user per month. "
                         "Enterprise plan: SSO, audit logs, custom data residency and a dedicated success manager. "
                         "Start a free trial."),
            "/security": ("Security at LedgerLoop",
                          "Security is core to how we handle financial data. LedgerLoop completed its SOC 2 Type I audit in 2026 "
                          "and is working towards SOC 2 Type II and ISO 27001 certification. "
                          "Enterprise customers can request our security questionnaire responses from the trust team."),
            "/careers": ("Careers at LedgerLoop",
                         "Open roles: GRC Analyst (Security & Compliance), Senior Backend Engineer, Enterprise Account Executive - EMEA. "
                         "We are expanding into Europe with a new office in London."),
            "/about": ("About LedgerLoop",
                       "Founded in 2021, LedgerLoop raised a $32M Series B in 2026 led by Lumen Ventures to expand into the enterprise market."),
        },
        "contacts": [
            {"first": "Maya", "last": "Raman", "title": "Head of Security & Compliance", "email": "maya@ledgerloop.example", "status": "valid", "confidence": 94},
            {"first": "Daniel", "last": "Okafor", "title": "CTO", "email": "daniel@ledgerloop.example", "status": "valid", "confidence": 91},
            {"first": "Priya", "last": "Nair", "title": "CEO & Co-founder", "email": "priya@ledgerloop.example", "status": "accept_all", "confidence": 80},
        ],
    },
    "shiftpilot.example": {
        "name": "ShiftPilot",
        "pages": {
            "/": ("ShiftPilot - Workforce scheduling software for multi-site operators",
                  "ShiftPilot is a workforce scheduling platform for businesses with hourly teams. "
                  "Our SaaS replaces spreadsheets with automated rotas, time tracking and payroll exports. "
                  "Now launching ShiftPilot Enterprise for retail chains with 500+ locations. Request a demo."),
            "/customers": ("Customers - ShiftPilot",
                           "Trusted by operators like Brisa Coffee and Kestrel Fitness, and now piloting with two Fortune 500 retailers."),
            "/careers": ("Jobs at ShiftPilot",
                         "We just raised our Series A. Open roles: Security Engineer (first security hire), Product Designer, Mid-Market Account Executive."),
            "/about": ("About ShiftPilot",
                       "ShiftPilot raised a $14M Series A in 2026 to build for enterprise operators."),
        },
        "contacts": [
            {"first": "Tom", "last": "Becker", "title": "CTO & Co-founder", "email": "tom@shiftpilot.example", "status": "valid", "confidence": 92},
            {"first": "Aisha", "last": "Khan", "title": "CEO", "email": "aisha@shiftpilot.example", "status": "valid", "confidence": 90},
        ],
    },
    "patchworkhealth.example": {
        "name": "Patchwork Health",
        "pages": {
            "/": ("Patchwork Health | Staffing software for hospitals",
                  "Patchwork Health is a B2B SaaS platform that helps hospitals and health systems fill clinical shifts. "
                  "Used by 60 NHS trusts and enterprise health systems across the US and UK."),
            "/trust": ("Trust Center - Patchwork Health",
                       "We protect patient and workforce data. HIPAA compliant. SOC 2 Type II report available under NDA. "
                       "ISO 27001 certification in progress, expected Q2. Hospital procurement teams send us security questionnaires weekly."),
            "/careers": ("Careers - Patchwork Health",
                         "Open roles: Compliance Manager, Information Security Analyst, Enterprise Sales Director (US)."),
            "/about": ("About Patchwork Health",
                       "Patchwork Health closed a $55M Series C in 2026 to expand across US health systems."),
        },
        "contacts": [
            {"first": "Elena", "last": "Vasquez", "title": "Chief Information Security Officer", "email": "elena.vasquez@patchworkhealth.example", "status": "valid", "confidence": 95},
            {"first": "Marcus", "last": "Hale", "title": "VP Engineering", "email": "marcus.hale@patchworkhealth.example", "status": "accept_all", "confidence": 82},
        ],
    },
    "orbitly.example": {
        "name": "Orbitly",
        "pages": {
            "/": ("Orbitly - The event API for product teams",
                  "Orbitly is a developer platform and API that lets product teams capture and route product events. "
                  "Start free, then scale with usage-based pricing. Teams at fast-growing B2B companies rely on Orbitly."),
            "/pricing": ("Pricing | Orbitly",
                         "Free, Team ($299/month) and Enterprise. Enterprise includes SSO, SLA, data residency, "
                         "and SOC 2 report (coming soon). Contact sales for enterprise pricing."),
            "/about": ("About Orbitly",
                       "Orbitly is backed by a $9M Series A. We're a remote team of 35 engineers and builders."),
        },
        "contacts": [
            {"first": "Sven", "last": "Lindqvist", "title": "CTO", "email": "sven@orbitly.example", "status": "valid", "confidence": 93},
            {"first": "Hannah", "last": "Cole", "title": "Head of Engineering", "email": "hannah@orbitly.example", "status": "unknown", "confidence": 61},
        ],
    },
    "cartwheel.example": {
        "name": "Cartwheel",
        "pages": {
            "/": ("Cartwheel - Meal plans your family will love",
                  "Cartwheel is a meal planning app for families. Download on the App Store and Google Play. "
                  "Plan your week, build a grocery list and cook together. Free for individuals, Cartwheel Plus is $4.99 per month."),
            "/about": ("About Cartwheel",
                       "Cartwheel raised a $2M seed round to help busy parents eat better."),
        },
        "contacts": [
            {"first": "Lily", "last": "Chen", "title": "Founder & CEO", "email": "lily@cartwheel.example", "status": "valid", "confidence": 88},
        ],
    },
    "northwindcloud.example": {
        "name": "Northwind Cloud",
        "pages": {
            "/": ("Northwind Cloud | Logistics platform for global shippers",
                  "Northwind Cloud is the logistics SaaS platform used by enterprise shippers in 40 countries. "
                  "Customers include three Fortune 100 manufacturers. Talk to sales."),
            "/security": ("Security - Northwind Cloud",
                          "Northwind Cloud maintains SOC 2 Type II, ISO 27001, ISO 27701 and PCI DSS certifications, "
                          "managed by our 30-person security and GRC organisation."),
            "/about": ("About Northwind Cloud",
                       "Northwind Cloud raised a $180M Series E in 2025 and is preparing for an IPO."),
        },
        "contacts": [
            {"first": "Graham", "last": "Price", "title": "Chief Compliance Officer", "email": "graham.price@northwindcloud.example", "status": "valid", "confidence": 90},
        ],
    },
    "quillstack.example": {
        "name": "Quillstack",
        "pages": {
            "/": ("Quillstack - Content operations platform for marketing teams",
                  "Quillstack is the content operations platform for B2B marketing teams. "
                  "Plan, write, approve and publish in one workspace. Trusted by enterprise brands like Arcwell Insurance and Teller Group. Book a demo."),
            "/pricing": ("Quillstack pricing",
                         "Pro $39 per seat per month. Enterprise: SAML SSO, granular permissions, audit trail and GDPR data processing agreement."),
            "/about": ("About Quillstack",
                       "Quillstack raised a $21M Series B in 2026. We are opening an office in Berlin to serve European enterprise customers."),
        },
        "contacts": [
            {"first": "Rosa", "last": "Martins", "title": "VP Engineering", "email": "rosa@quillstack.example", "status": "valid", "confidence": 89},
            {"first": "Ben", "last": "Adler", "title": "CEO", "email": "ben@quillstack.example", "status": "valid", "confidence": 90},
        ],
    },
    "brightdesk.example": {
        "name": "Brightdesk",
        "pages": {
            "/": ("Brightdesk",
                  "Brightdesk. Customer support, simplified. Sign up for the waitlist."),
        },
        "contacts": [
            {"first": "Omar", "last": "Haddad", "title": "Co-founder", "email": "omar@brightdesk.example", "status": "unknown", "confidence": 55},
        ],
    },
    "tessellate.example": {
        "name": "Tessellate AI",
        "pages": {
            "/": ("Tessellate AI | Analytics copilots for enterprise data teams",
                  "Tessellate AI is a B2B SaaS platform that gives enterprise data teams AI copilots on top of their warehouse. "
                  "Customers include Fortune 500 insurers and global banks. Request a demo."),
            "/trust": ("Tessellate Trust Center",
                       "Enterprise buyers ask us how customer data is handled by AI models. We are SOC 2 Type I and pursuing SOC 2 Type II, "
                       "ISO 27001 and ISO 42001. Our security questionnaire backlog is handled by the security team."),
            "/careers": ("Careers at Tessellate",
                         "Hiring: Head of Compliance (first GRC hire), Staff ML Engineer, Enterprise Account Executive (New York)."),
            "/about": ("About Tessellate",
                       "Tessellate raised a $40M Series B in 2026 to expand in North America and Europe."),
        },
        "contacts": [
            {"first": "Jonah", "last": "Weiss", "title": "Head of Security", "email": "jonah@tessellate.example", "status": "valid", "confidence": 92},
            {"first": "Ama", "last": "Mensah", "title": "CTO", "email": "ama@tessellate.example", "status": "valid", "confidence": 93},
        ],
    },
    "fernway.example": {
        "name": "Fernway Studio",
        "pages": {
            "/": ("Fernway Studio - Brand and web design agency",
                  "Fernway is an independent design agency. We craft brands, websites and campaigns for ambitious companies. "
                  "See our case studies and get in touch for a project quote."),
        },
        "contacts": [
            {"first": "Clara", "last": "Brooks", "title": "Creative Director", "email": "clara@fernway.example", "status": "valid", "confidence": 85},
        ],
    },
}


DEMO_DOMAINS = list(COMPANIES.keys())


def demo_pages(domain: str) -> dict[str, tuple[str, str]] | None:
    entry = COMPANIES.get(domain)
    return entry["pages"] if entry else None


def demo_contacts(domain: str) -> list[dict] | None:
    entry = COMPANIES.get(domain)
    return entry["contacts"] if entry else None


# Reply scenarios for the interactive demo inbox ("Simulate incoming reply").
REPLY_TEMPLATES: list[dict] = [
    {"id": "interested", "label": "Interested",
     "body": "Thanks for reaching out - this is timely. We're getting more security reviews from enterprise prospects. Happy to learn more about how Sprinto works."},
    {"id": "meeting_requested", "label": "Asks for times",
     "body": "Sounds relevant. Can you send me a few times next week for a quick call?"},
    {"id": "meeting_proposed", "label": "Proposes a time",
     "body": "Sure, let's talk. How about {proposed}? Send an invite if that works."},
    {"id": "objection", "label": "Objection (already use a tool)",
     "body": "We already track SOC 2 controls in spreadsheets and our auditor seems fine with it, so not sure we need another tool right now."},
    {"id": "product_question", "label": "Product question",
     "body": "Does Sprinto integrate with Jira and AWS, and how does pricing work for a team of 80?"},
    {"id": "out_of_office", "label": "Out of office",
     "body": "I'm out of office until {return_date} with limited access to email. I'll reply when I'm back."},
    {"id": "not_interested", "label": "Not interested",
     "body": "Not interested, thanks."},
    {"id": "unsubscribe", "label": "Unsubscribe",
     "body": "Please remove me from your list and don't email me again."},
]
