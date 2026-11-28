import pandas as pd

# Exemple simple avec Pandas

# Créer un tableau de données
donnees = {
    "Nom": ["Amina", "Jean", "Myles", "Sarah"],
    "Age": [18, 21, 17, 20],
    "Ville": ["Lubumbashi", "Kinshasa", "Kolwezi", "Goma"]
}

df = pd.DataFrame(donnees)

# Afficher le tableau
print("=== Tableau des données ===")
print(df)

# Afficher quelques informations
print("\n=== Les 2 premières lignes ===")
print(df.head(2))

print("\n=== Moyenne des âges ===")
print(df["Age"].mean())

# Enregistrer les données dans un fichier CSV
df.to_csv("personnes.csv", index=False, encoding="utf-8")

print("\nFichier personnes.csv créé avec succès !")
