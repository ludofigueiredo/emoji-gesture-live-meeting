# emoji-gesture-live-meeting

Affiche un emoji sur ta vidéo quand tu fais un geste de la main, pendant une visio (Google Meet, Zoom, Teams…).

Le script lit ta webcam, détecte tes mains avec MediaPipe, colle l'emoji (ou le modèle 3D, ou le logo) sur l'image, puis envoie le résultat vers une **caméra virtuelle**. Dans la visio, tu choisis cette caméra à la place de ta webcam.

Trois modes (`--mode`) :

- **`thumb` (défaut)** : quand tu fais un **pouce levé** ou un **W** (deux mains en V collées côte à côte) ou un **coeur** (deux mains), quelque chose apparaît sur ta main : le **dino** 3D (`assets/emojis/dino.glb`) pour le pouce levé, le **logo** `assets/wesype_logo.jpg` pour le W, et un **❤️** (Fluent Emoji) pour le coeur. L'affichage se place sur ta main (ou entre tes deux mains pour le W), la suit, et disparaît ~1 s après la fin du geste. Le dino s'incline avec ta main ; le logo reste droit.
- **`follow`** : le modèle remplace ta main en permanence et tourne en 3D comme elle (orientation calculée avec les points 3D de MediaPipe).
- **`gesture`** : un emoji 2D qui dépend du geste, fixe en haut à gauche :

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
# télécharger le modèle dans models/hand_landmarker.task (voir le Makefile)
.\.venv\Scripts\python main.py
```

## Commandes make

| Commande | Effet |
|---|---|
| `make setup` | Crée le venv, installe les dépendances, télécharge le modèle |
| `make run` | Lance vers la caméra virtuelle |
| `make preview` | Pareil, avec une fenêtre d'aperçu locale (`q` pour quitter) |
| `make test-cam` | Ouvre OBS puis lance vers la caméra virtuelle : tu vois dans OBS exactement ce que Meet recevra (voir ci-dessous) |
| `make test-local` | Aperçu seul dans une fenêtre, sans OBS ni caméra virtuelle |
| `make clean` | Supprime le venv |

Le Makefile exécute ses commandes avec PowerShell : elles marchent depuis cmd, PowerShell ou Git Bash.

### Tester avec OBS

La première fois, dans OBS : **Sources > + > Périphérique de capture vidéo > OBS Virtual Camera**. OBS retient cette source ensuite. Ne clique pas sur « Démarrer la caméra virtuelle » dans OBS.

## Options

Passe-les avec `ARGS`, par exemple `make run ARGS="--camera 1 --size 260"`.

| Option | Défaut | Rôle |
|---|---|---|
| `--camera N` | 1 | Index de la webcam |
| `--width`, `--height` | 1280, 720 | Résolution |
| `--fps` | 30 | Images par seconde de la caméra virtuelle |
| `--mode` | thumb | `thumb`, `follow` ou `gesture` (voir plus haut) |
| `--w-image FICHIER` | `assets/wesype_logo.jpg` | Image affichée pour le W (PNG avec transparence ou JPG) ; `none` = le modèle 3D comme les autres gestes |
| `--model FICHIER` | `assets/emojis/dino.glb` | Modèle 3D (`.glb`, `.gltf`, `.obj`) ; `builtin` = pouce levé généré par le code |
| `--model-rot rx,ry,rz` | 90,0,0 pour le dino, sinon 0,0,0 | Correction d'orientation du modèle, en degrés |
| `--flip-hand` | off | Inverse la face du modèle (si tu vois son dos au lieu de sa face) |
| `--flat` | off | Mode follow : image 2D (Fluent Emoji) au lieu du modèle 3D |
| `--scale X` | 3.5 | Mode follow : taille du pouce, en multiple de la longueur de la paume |
| `--smooth X` | 0.6 | Mode follow : 0 = très fluide mais lent, 1 = brut |
| `--triggers LISTE` | thumbs_up,w,heart | Mode thumb : gestes qui affichent le modèle (`thumbs_up`, `w` = deux V côte à côte, `heart` = coeur à deux mains, `w3` = trois doigts d'une main, `open_palm`, `victory`) |
| `--thumb-ext X` | 0.6 | Seuil de « pouce tendu » pour le pouce levé et la main ouverte (voir les valeurs mesurées dans l'aperçu) |
| `--detect-width PX` | 640 | Largeur de l'image envoyée au détecteur de mains (plus petit = plus rapide ; 0 = taille réelle) |
| `--stats` | off | Affiche toutes les 5 s les images/s et le temps de traitement (diagnostic du lag) |
| `--heart-tol X` | 1.0 | Tolérance du coeur à deux mains : plus grand = plus facile à déclencher |
| `--stable N` (modes thumb et gesture) | 5 | Images consécutives requises avant d'afficher l'emoji (anti-clignotement) |
| `--hold S` (modes thumb et gesture) | 1.0 | Secondes d'affichage après la fin du geste |
| `--size PX` | 200 | Taille de l'emoji |
| `--preview` | off | Fenêtre d'aperçu locale |
| `--no-vcam` | off | N'utilise pas la caméra virtuelle |

## Structure

- `render3d.py` : modèle 3D, rendu OpenGL hors écran, calcul de l'orientation de la main
- `main.py` : capture, détection des gestes, overlay, caméra virtuelle
- `models/hand_landmarker.task` : modèle MediaPipe (téléchargé par `make setup`)
- `assets/wesype_logo.jpg` : logo affiché pour le W
- `assets/emojis/` : `dino.glb` (modèle 3D), cœur et emojis 2D du mode `gesture` (Microsoft [Fluent Emoji](https://github.com/microsoft/fluentui-emoji), licence MIT, texte dans `LICENSE-fluentui-emoji.txt`)

## Le coeur à deux mains

Le coeur est reconnu quand les **bouts des deux pouces se touchent** (en bas), les **bouts des deux index se touchent** (en haut), et que ces deux points sont bien séparés (sinon ce serait deux mains simplement jointes). Les distances sont mesurées en longueurs de paume. L'aperçu affiche la ligne `coeur : pouces … index … ecart …` avec les seuils et `OUI`/`non` : si ton coeur n'est pas reconnu, regarde quelle valeur dépasse son seuil, puis augmente `--heart-tol` (par exemple `make test-local ARGS="--heart-tol 1.5"`).

## Utiliser son propre modèle 3D

Le modèle par défaut est `assets/emojis/dino.glb`. Pour en changer, télécharge un `.glb` (par exemple [le pack de mains FUZE](https://teamfuze.itch.io/hands-3d-pack), ou un modèle Sketchfab dont la licence te convient) et lance :

```bash
make run ARGS="--model chemin/vers/pouce.glb"
```

Le modèle est recentré et mis à l'échelle automatiquement. Convention d'orientation attendue : Y vers le haut, Z vers la caméra (face visible) ; le dino, lui, est couché et reçoit donc une correction de 90° sur X par défaut. Si ton modèle est orienté autrement, corrige avec `--model-rot`, par exemple `--model-rot -90,0,0`. Vérifie la licence du modèle avant de l'utiliser en réunion publique.

## Voir ce que détecte le script

Dans la fenêtre d'aperçu (`make preview`, `make test-local`, `make test-cam` avec `--preview`), le script dessine le squelette de chaque main (21 points) et affiche les mesures utilisées : état de chaque doigt (I = index, M = majeur, R = annulaire, A = auriculaire ; 1 = tendu), « pouce tendu » comparé au seuil, hauteur du pouce, et le geste reconnu. Bout de doigt vert = tendu, rouge = replié. Ce dessin n'est jamais envoyé dans Meet.

## Régler la détection

La reconnaissance des gestes est dans la fonction `classify` de `main.py`. Un doigt est considéré tendu quand son bout est plus loin du poignet que son articulation du milieu ; le pouce levé exige en plus que le pouce pointe nettement vers le haut. Selon l'angle de la main et la caméra, il peut y avoir des faux positifs ou des gestes manqués : regarde les mesures affichées par `make test-local` (voir plus haut) et ajuste `--thumb-ext` (pouce levé, main ouverte) ou `--heart-tol` (coeur à deux mains). Les autres seuils (`1.1` pour un doigt tendu, `0.6` pour la hauteur du pouce) sont dans `finger_states` et `classify`.

## Si ça lag dans Meet

- Lance avec `--stats` : `make run ARGS="--stats"`. Si « images/s » est nettement sous 30, ou « traitement » au-dessus de ~30 ms, le script est trop lent pour ta machine : baisse `--detect-width` (ex. 480) ou la résolution (`--width 960 --height 540`).
- Si « images/s » est à ~30 et que ça lag quand même, le retard vient de la visio : Meet recompresse la vidéo et ajoute sa propre latence. Les autres participants voient toujours un léger décalage par rapport à ton aperçu local.
- Ferme les programmes qui utilisent la webcam ou le GPU, et laisse l'aperçu (`--preview`) éteint pendant la réunion : le dessin du squelette coûte du temps.

## Dépannage

- **« Caméra virtuelle indisponible »** : OBS Studio n'est pas installé, ou sa caméra virtuelle est déjà démarrée dans OBS.
- **Image grise avec un engrenage ou noire** : mauvaise caméra. Liste-les (`.venv/Scripts/python -c "from pygrabber.dshow_graph import FilterGraph as F; print(F().get_input_devices())"` après `pip install pygrabber`) et choisis l'index avec `--camera N`.
- **« Webcam introuvable »** : essaie un autre `--camera N`, et vérifie qu'aucune autre application n'utilise la webcam.
- **La caméra virtuelle n'apparaît pas dans Meet** : recharge la page Meet après avoir lancé le script.
- **L'image est noire** : la webcam est utilisée par un autre programme (par exemple un `make` encore ouvert dans un autre terminal).
- **Le script doit tourner pendant toute la réunion.**
