"""The kit's name and short handle, in one place. Text shown to a person takes them from here."""

NAME = "human-in-the-way"
HANDLE = "hitw"

# Environment variables the kit reads start with this.
ENV_PREFIX = HANDLE.upper() + "_"

# The header the dashboard's page sends with every request.
TOKEN_HEADER = "X-" + HANDLE.capitalize() + "-Token"

# The kit's repository, whose releases list says what each version adds.
REPOSITORY = "https://github.com/saberhq/human-in-the-way"
