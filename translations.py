"""
Menu names in English and Dzongkha. Only the menus are translated; the pages stay in English.

DRAFT: these Dzongkha words are a first attempt and should be checked by a Dzongkha speaker before the meet.
To fix or add a word, edit the right-hand side below. Anything missing simply shows in English.
"""
import streamlit as st

LANGUAGES = ["English", "རྫོང་ཁ"]

# The short names shown in the phone menu row, in the same order as the pages in app.py
SHORT_LABELS = ["Overview", "Collaborators", "Interests", "Meet-ups", "Board", "Passport", "My space", "Skills",
                "Registrations"]

DZONGKHA = {
    "Overview": "སྤྱི་བསྡོམས།",
    "Find collaborators": "མཉམ་འབྲེལ་འཚོལ།",
    "Collaborators": "མཉམ་འབྲེལ།",
    "Explore interests": "དགའ་ཕྱོགས་ལྟ་ཞིབ།",
    "Interests": "དགའ་ཕྱོགས།",
    "Meet-ups": "ཕྲད་འཛོམས།",
    "Collaboration board": "མཉམ་འབྲེལ་བརྡ་ཐོ།",
    "Board": "བརྡ་ཐོ།",
    "Networking passport": "འབྲེལ་ལམ་ཡིག",
    "Passport": "ལམ་ཡིག",
    "My space": "ངེའི་ས་ཁོངས།",
    "Skills landscape": "ལག་རྩལ་ལྟ་ཞིབ།",
    "Skills": "ལག་རྩལ།",
    "Registrations": "ཐོ་བཀོད།",
}


def t(text):
    """The menu name in the chosen language (English when there is no translation)."""
    if st.session_state.get("lang") == "རྫོང་ཁ":
        return DZONGKHA.get(text, text)
    return text
