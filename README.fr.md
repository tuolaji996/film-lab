# Film Lab · 映修

[English](README.md) · **Français** · [繁體中文](README.zh-TW.md) · [Dernière version](https://github.com/tuolaji996/film-lab/releases/latest)

Restaurez vos anciens films dans un navigateur, sur votre propre machine Linux. Envoyez une vidéo, vérifiez cinq secondes du résultat, puis réutilisez la même source pour traiter le film entier. Par défaut, une vidéo de 640×360 passe à 1920×1080. Un film en 4:3 conserve ses proportions à 1440×1080.

![Film Lab après la restauration de cinq secondes de vidéo sur GPU, avec aperçu et téléchargement du résultat en 1080p](docs/images/demo-fr.png)

*Cet extrait de cinq secondes est passé de 360p à 1080p avec FSRCNNX sur une Radeon RX 6900 XT.*

## Image GPU pour Linux amd64

```bash
docker pull ghcr.io/tuolaji996/film-lab:gpu
```

Consultez le [guide Docker](docs/docker.md#prebuilt-gpu-image) pour lancer le conteneur sur AMD, Intel, NVIDIA ou Hyper-V GPU-PV. Avec Docker Engine et le pilote du GPU sur l’hôte, vous pouvez lancer cette image sans compilation locale ni installation de Ruby ou Python. La [restauration des visages](docs/docker.md#optional-portrait-enhancement) télécharge ses modèles à la première utilisation.

## Démarrage rapide

Pour une installation native sous Linux x86-64, prévoyez Git, Ruby 3.1 ou une version ultérieure, Puma, Rack et Nginx. Sous Ubuntu, le lanceur peut télécharger les paquets manquants avec APT et les extraire localement. Il utilise `uv` pour préparer le moteur vidéo Python 3.12. Si `uv` manque, prévoyez Python 3 avec `venv` et pip pour son installation. La première installation nécessite Internet. Le traitement des vidéos reste local.

```bash
git clone https://github.com/tuolaji996/film-lab.git
cd film-lab
./deploy.sh
```

Ouvrez l’adresse affichée dans le terminal. **Par défaut, l’accès est local et le port est choisi aléatoirement.** Laissez le terminal ouvert pendant le traitement. Utilisez Ctrl+C pour arrêter le service. La configuration de base utilise FFmpeg pour réduire le bruit, accentuer les détails et agrandir l’image, sans télécharger de modèle.

Pour construire l’image et démarrer en arrière-plan, exécutez `./deploy.sh --docker` avec un compte ordinaire autorisé à utiliser Docker. Le [lanceur](deploy.rb) requiert Ruby 3.1 ou une version ultérieure, Docker Engine et Compose v2. Le conteneur inclut les dépendances web et vidéo. Pour arrêter le service, exécutez `docker compose down` dans le même répertoire. Consultez le [guide Docker](docs/docker.md).

## Restaurer un film

1. Choisissez un fichier MP4, MOV, MKV ou AVI. Gardez **Automatique**, **1080p** et **Essai 5 s**, puis cliquez sur **Lancer la restauration**.
2. Consultez l’aperçu dans la file d’attente. Pour un gros plan, essayez **Améliorer les visages** dans le cadre d’un usage non commercial. Comparez les yeux et la bouche en mouvement. Les détails générés peuvent modifier les traits.
3. Sélectionnez **Réutiliser la source**, puis **Vidéo entière** et relancez le traitement. Téléchargez le MP4. **Supprimer** arrête la tâche et efface ses fichiers sur le serveur, y compris la vidéo exportée. L’original sur votre appareil et les copies téléchargées restent intacts.

Les **Réglages avancés** permettent de choisir un moteur installé, une sortie 720p ou 4×, un essai de 60 secondes, un instant de départ et un sous-dossier de destination. Le mode automatique privilégie FSRCNNX, puis SRMD, puis FFmpeg. Sélectionnez RealBasicVSR manuellement pour exploiter les images voisines.

### Première utilisation de la restauration des visages

Avec la version 1.1.0, cochez **Améliorer les visages** avant de lancer une tâche. La première tâche qui utilise cette option télécharge YuNet, CodeFormer et leurs licences par HTTPS (environ 360 Mio), vérifie leurs empreintes SHA-256 et les enregistre dans `$FILM_DATA/models` (`/data/models` sous Docker). Conservez ce dossier pour les réutiliser hors ligne. L’application accepte aussi les fichiers vérifiés du dossier `models/` de l’application ou du chemin indiqué par `FILM_MODEL_ROOT`. L’image publiée ne contient pas les poids de ces modèles. L’ancienne option `--faces` du lanceur reste sans effet. **Usage non commercial uniquement.** Consultez les [sources et licences des modèles](docs/models.md).

## Réseau local et stockage

```bash
./deploy.sh --lan --port 8765 --data "$HOME/film-state" --output "$HOME/Videos/Restored"
```

- `--lan` choisit l’interface réseau par défaut. Si plusieurs interfaces sont disponibles, précisez une adresse IPv4 privée de la machine avec `--lan 192.168.1.50`. Sur l’autre appareil, ouvrez l’adresse avec le port affiché. Omettez `--port` pour un port aléatoire ou choisissez une valeur de 1024 à 65535.
- La création du mot de passe pour le réseau local nécessite OpenSSL. Au premier lancement en réseau, le mot de passe généré pour le compte `film` est enregistré dans `login.txt` sous `--data`. **Utilisez uniquement un réseau local de confiance.** L’authentification HTTP Basic de Nginx laisse les échanges en clair. Tous les utilisateurs ont accès à la même file et peuvent télécharger ou supprimer les vidéos. Évitez toute exposition à Internet.
- `--data` contient les sources envoyées, les identifiants et les points de reprise. `--output` reçoit les MP4. Les valeurs par défaut sont `./film-data` et `./exports`. Choisissez deux dossiers accessibles en écriture, distincts, non imbriqués et hors de `web/`. Conservez les mêmes chemins pour retrouver les exports des tâches précédentes.
- Un point de reprise correspond à environ une minute de vidéo terminée. Prévoyez la place pour la source, les segments temporaires, le MP4 final et une réserve de 2 Gio. Une résolution supérieure peut donner un fichier plus volumineux que l’original.

## GPU et virtualisation

| Environnement | Traitement et vérification |
| --- | --- |
| Linux x86-64 en mode natif | Traitement sur processeur testé sous Ubuntu 26.04. Le décodage et la mise à l’échelle par VA-API sont possibles pour certaines sources H.264. |
| Hôte Windows 11, Hyper-V, invité Ubuntu 26.04, AMD Radeon RX 6900 XT 16 Go | Testé avec GPU-PV. FSRCNNX utilise OpenGL via D3D12. SRMD utilise NCNN et le calcul Vulkan expérimental de Mesa Dozen. |
| Autres GPU compatibles OpenGL 4.3 | FSRCNNX détecte l’accélération matérielle via EGL ou GLX. Les autres modèles, WSL et le passage direct PCI restent à vérifier. Le moteur SRMD cible la RX 6900 XT. |
| Docker Compose | Processeur par défaut. Les configurations GPU sont disponibles, mais leur fonctionnement de bout en bout sur Docker Engine reste à vérifier. |

Sous Hyper-V, installez d’abord le [pilote AMD GPU-PV associé](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv). Vérifiez les [prérequis de compilation](gpu/README.md) avant d’utiliser `--vulkan`. Cette configuration s’appuie sur D3D12 et fonctionne sans ROCm.

| Option | Composants installés |
| --- | --- |
| `--gl` | [FSRCNNX](glai/README.md) avec accélération matérielle OpenGL. Sous Docker, active uniquement OpenGL, y compris sous Hyper-V. |
| `--vulkan` | En mode natif, compile Dozen et [SRMD](ncnn/README.md) et inclut `--gl`. Sous Docker, équivaut à `--gpu hyperv`. |
| `--vsr` | [RealBasicVSR](vsr_vendor/README.md) avec PyTorch sur processeur. Le traitement des images voisines peut prendre plusieurs secondes par image. |

Combinez les options selon vos besoins, par exemple `./deploy.sh --gl --face-threads 4` pour limiter CodeFormer à quatre fils d’exécution. Les réseaux de neurones ciblent les vidéos de basse résolution et peuvent réduire la taille des images avant traitement. Conservez l’original pour vos archives.

### GPU sous Docker et traitement des visages

Lancez `./deploy.sh --docker --gpu` pour la détection automatique, ou précisez `--gpu hyperv`, `--gpu nvidia` ou `--gpu dri`. La détection vérifie successivement Hyper-V, NVIDIA et DRI pour AMD ou Intel. Installez les pilotes sur l’hôte. Hyper-V exige OpenGL et Vulkan, sauf avec `./deploy.sh --docker --gl`. Si le test d’un modèle requis échoue, le démarrage est interrompu. Les GPU NVIDIA exigent NVIDIA Container Toolkit. Pour AMD ou Intel, sélectionnez le périphérique avec `FILM_RENDER_NODE`. Voir le [guide Docker](docs/docker.md).

Pour un usage personnel, `./deploy.sh --docker --face-threads 6` autorise jusqu’à six fils d’exécution sur le processeur pour CodeFormer uniquement. La valeur par défaut `0` active le réglage automatique. L’affinité processeur et les quotas cgroup s’appliquent en mode natif et sous Docker.

## Compression automatique

Chaque moteur produit un MP4 en H.264 (libx264, CRF 21, préréglage fast, yuv420p) à fréquence d’images constante. La première piste audio, si elle existe, est encodée en AAC stéréo à 128 kbit/s. Les autres pistes audio, les sous-titres et les chapitres sont omis.

## Architecture de Film Lab

```mermaid
flowchart TD
    UI["Navigateur · web/"] --> N["Nginx · gateway.rb"]
    N --> P["Puma + Rack · server.rb"]
    P --> Q["File de traitement · queue.rb"]
    Q --> M["Modèles de visages en option · face_models.rb"]
    M --> W["Python 3.12 · render.py"]
    Q --> W
    W --> G["Mise à l’échelle sur GPU · FSRCNNX / SRMD"]
    W --> C["Restauration sur CPU · FFmpeg / RealBasicVSR"]
    G --> F["Visages en option · CodeFormer"]
    C --> F
    F --> E["FFmpeg · H.264 MP4"]
    E --> D["Aperçu et téléchargement · /exports"]
```

L’[interface web](web/) envoie les requêtes à [Nginx](gateway.rb), qui les transmet par un socket Unix privé à l’[application Ruby Rack](server.rb) hébergée par Puma. La [file de traitement](queue.rb) prépare les [modèles de visages](face_models.rb) à la demande et confie une tâche à la fois au [moteur Python 3.12](render.py). Dans Docker, le [gestionnaire de stockage](storage.rb) conserve les sources, les points de reprise et les modèles en cache dans `/data` et les vidéos terminées dans `/exports`.
