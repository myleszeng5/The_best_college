import json
import os

# 1. On ouvre son cahier s'il existe, sinon on crée un cahier vide
if os.path.exists("myles_memoire.json"):
    with open("myles_memoire.json", "r") as f:
        memoire = json.load(f)
else:
    memoire = {}

def myles(question):
    question = question.lower()
    if question in memoire:
        return memoire[question]
    if "bonjour" in question or "salut" in question:
        return "Salut, c'est MYLES IA. Tu veux quoi aujourd'hui ?"
    elif "bolder" in question:
        return "BOLDER aide les gens à Kolwezi."
    elif "combien" in question or "prix" in question:
        return "Pour un site simple, c'est 75 000 FC."
    elif "qui t'a créé" in question:
        return "C'est MZ qui m'a créé à Kolwezi."
    return None

while True:
    toi = input("Toi : ")
    if toi == "stop":
        print("MYLES IA : Bye MZ !")
        break

    reponse = myles(toi)

    if reponse is None:
        print("MYLES IA : Je ne connais pas. Je dois répondre quoi ?")
        nouvelle = input("Toi, apprends-moi : ")
        memoire[toi.lower()] = nouvelle

        # 2. C'EST ICI LE localStorage DE PYTHON : on sauvegarde dans le fichier
        with open("myles_memoire.json", "w") as f:
            json.dump(memoire, f)

        print("MYLES IA : Merci MZ, j'ai retenu POUR TOUJOURS !")
    else:
        print("MYLES IA :", reponse)