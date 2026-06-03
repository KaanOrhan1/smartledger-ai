HELP_COMMANDS = {"hi", "hello", "start", "help", "examples"}

ONBOARDING_MESSAGE = (
    "Hey, I'm SmartLedger.\n"
    "Send expenses like:\n"
    "- Tesco GBP 32\n"
    "- Uber GBP 14\n"
    "- Lunch GBP 12\n\n"
    "Then ask:\n"
    "- How much did I spend this month?\n"
    "- What was my biggest category?\n\n"
    "If I get something wrong, say:\n"
    "- no it was GBP 23\n"
    "- delete that\n\n"
    "Privacy controls:\n"
    "- privacy\n"
    "- export my data\n"
    "- delete my data\n"
    "- stop"
)


def is_help_command(text: str) -> bool:
    return text.strip().lower() in HELP_COMMANDS
