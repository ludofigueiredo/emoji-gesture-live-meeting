# emoji-gesture-live-meeting

Affiche un emoji sur ta vidéo quand tu fais un geste de la main, pendant une visio (Google Meet, Zoom, Teams…).

Le script lit ta webcam, détecte la main avec MediaPipe, colle l'emoji sur l'image, puis envoie le résultat vers une **caméra virtuelle**. Dans la visio, tu choisis cette caméra à la place de ta webcam.

| Geste | Emoji |
|---|---|
| Pouce levé | 👍 |
| Main ouverte | ✋ |
| V (index + majeur) | ✌️ |

L'emoji est visible par tous les participants, mais il n'apparaît pas dans la barre de réactions de Meet : il fait partie de l'image.

## Prérequis

- Windows 11
- Python 3.13 (testé ; les versions récentes de MediaPipe sont requises)
- [OBS Studio](https://obsproject.com), uniquement pour son pilote de caméra virtuelle :

  ```powershell
  winget install --id OBSProject.OBSStudio -e
  ```

  Pas besoin d'ouvrir OBS. Ne démarre pas sa caméra virtuelle pendant que le script tourne.

## Installation et lancement

```bash
make setup     # venv, dépendances, modèle MediaPipe
make run       # envoie vers la caméra virtuelle
```

Puis, dans Meet (ou Zoom, Teams…), choisis **OBS Virtual Camera** comme caméra.

Sans `make` :

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
# télécharger le modèle dans models/hand_landmarker.task (voir Makefile)
.\.venv\Scripts\python main.py
```

## Commandes make

| Commande | Effet |
|---|---|
| `make setup` | Crée le venv, installe les dépendances, télécharge le modèle |
| `make run` | Lance vers la caméra virtuelle |
| `make preview` | Pareil, avec une fenêtre d'aperçu locale (`q` pour quitter) |
| `make test-cam` | Aperçu seul, sans caméra virtuelle (utile pour tester les gestes) |
| `make clean` | Supprime le venv et les emojis générés |

Les commandes make utilisent `mkdir`, `curl` et `rm` : lance-les depuis Git Bash.

## Options

Passe-les avec `ARGS`, par exemple `make run ARGS="--camera 1 --size 260"`.

| Option | Défaut | Rôle |
|---|---|---|
| `--camera N` | 0 | Index de la webcam |
| `--width`, `--height` | 1280, 720 | Résolution |
| `--fps` | 30 | Images par seconde de la caméra virtuelle |
| `--stable N` | 5 | Images consécutives requises avant d'afficher l'emoji (anti-clignotement) |
| `--hold S` | 1.5 | Secondes d'affichage après la fin du geste |
| `--size PX` | 200 | Taille de l'emoji |
| `--preview` | off | Fenêtre d'aperçu locale |
| `--no-vcam` | off | N'utilise pas la caméra virtuelle |

## Structure

- `main.py` : capture, détection des gestes, overlay, caméra virtuelle
- `models/hand_landmarker.task` : modèle MediaPipe (téléchargé par `make setup`)
- `emojis/` : PNG générés au premier lancement avec la police Segoe UI Emoji

## Régler la détection

La reconnaissance des gestes est dans la fonction `classify` de `main.py`. Un doigt est considéré tendu quand son bout est plus loin du poignet que son articulation du milieu ; le pouce levé exige en plus que le pouce pointe nettement vers le haut. Selon l'angle de la main et la caméra, il peut y avoir des faux positifs ou des gestes manqués : ajuste les seuils (`1.1`, `0.9`, `0.6`) en observant le résultat avec `make preview`.

## Dépannage

- **« Caméra virtuelle indisponible »** : OBS Studio n'est pas installé, ou sa caméra virtuelle est déjà démarrée dans OBS.
- **« Webcam introuvable »** : essaie `--camera 1`, et vérifie qu'aucune autre application n'utilise la webcam.
- **La caméra virtuelle n'apparaît pas dans Meet** : recharge la page Meet après avoir lancé le script.
- **Le script doit tourner pendant toute la réunion.**
