"""Categories and built-in keyword rules. Add your own rules from the Rules tab."""
import re

CATEGORIES = [
    "Shopping", "Household Online Delivery", "Restaurant", "Investment",
    "Automobile", "Groceries", "Home Services", "Utilities & Bills", "Rent & Housing", "Health", "Travel",
    "Entertainment", "Insurance", "Loan EMI", "Cash Withdrawal", "Fees & Charges",
    "Income", "Transfer", "Credit Card Payment", "Uncategorized",
]

# Money moving between your own accounts: never counted as spend or income.
# (Card purchases are counted from the card statement, so the bill payment is not.)
NEUTRAL = {"Transfer", "Credit Card Payment"}

DEFAULT_RULES = {
    "Shopping": "amazon, flipkart, myntra, ajio, meesho, nykaa, decathlon, croma, "
                "reliance digital, lifestyle, westside, zudio, pantaloons, shoppers stop, ikea",
    "Household Online Delivery": "blinkit, zepto, bigbasket, instamart, swiggy instamart, "
                "jiomart, amazon pay in grocery, amazon fresh, flipkart minutes, dmart, milkbasket, country delight, grofers",
    "Restaurant": "swiggy, zomato, restaurant, cafe, hotel, dominos, mcdonald, kfc, "
                "starbucks, pizza, barbeque, burger king, subway, bakery, dhaba, eatclub, "
                "tea shop, samosa, sandwich",
    "Investment": "zerodha, groww, upstox, kuvera, mutual fund, sip, ppf, nps, indmoney, "
                "indian clearing corp, bse star mf, smallcase, recurring deposit, fixed deposit",
    "Automobile": "petrol, petrolium, petroleum, fuel, hpcl, bpcl, iocl, indian oil, bharat petroleum, "
                "hindustan petroleum, shell, nayara, fastag, parking, car service, "
                "bike service, motors, automobiles, tyre, maruti, hyundai, honda, pitstop, gomechanic",
    "Groceries": "provision, kirana, general store, super market, supermarket",
    "Home Services": "urban company",
    "Utilities & Bills": "electricity, msedcl, mahadiscom, airtel, jio, vodafone, broadband, "
                "gas bill, mngl, recharge, billdesk",
    "Rent & Housing": "rent, maintenance, society, nobroker",
    "Health": "pharmacy, pharmeasy, apollo, chemist, 1mg, netmeds, hospital, clinic, diagnostic, medical",
    "Travel": "amazon pay in flights, flights, irctc, uber, ola, rapido, makemytrip, goibibo, indigo, air india, redbus, metro",
    "Entertainment": "netflix, spotify, hotstar, prime video, bookmyshow, pvr, inox, youtube",
    "Insurance": "insurance, lic of india, premium",
    "Loan EMI": "emi, loan",
    "Cash Withdrawal": "atm, cash wdl, nwd, cash withdrawal",
    "Fees & Charges": "charges, annual fee, late fee, penalty, gst on",
    "Income": "salary, interest paid, int pd, dividend",
    "Credit Card Payment": "credit card payment, cc payment, creditcard, cred club, "
                "payment received, autopay thank you, card bill",
    "Transfer": "self transfer, own account",
}


def _matches(keyword, text):
    # Whole words only, so "ola" does not match "chola" and "sip" not "gossip".
    # A plural or "'s" ending is allowed (dominos, mcdonald's).
    return re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?:'?s)?(?![a-z])", text)


def categorize(description, direction, user_rules):
    """user_rules: [(keyword, category)]. Your rules win; then the longest keyword."""
    text = re.sub(r"\s+", " ", description.lower())
    for rules in (user_rules, _BUILTIN):
        hits = [(len(k), c) for k, c in rules if _matches(k, text)]
        if hits:
            return max(hits)[1]
    return "Uncategorized"


_BUILTIN = [(k.strip(), c) for c, ks in DEFAULT_RULES.items() for k in ks.split(",")]
