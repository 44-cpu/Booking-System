import json, math, hashlib, struct, shutil, re, uuid
from datetime import date
from pathlib import Path
from PIL import Image
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from tickets.models import Bus, CoachMedia, SeatView


def require(condition, message):
    if not condition:
        raise CommandError(message)


def vector(x, size, low=-100, high=100):
    require(
        len(x) == size
        and all(
            type(n) in (float, int) and math.isfinite(n) and low <= n <= high for n in x
        ),
        "Invalid calibration",
    )


class Command(BaseCommand):
    help = "Import a reviewed physical coach revision with calibrated survey and local media"

    def add_arguments(self, p):
        p.add_argument("manifest", type=Path)

    def handle(self, manifest, **options):
        try:
            self.ingest(manifest.resolve())
        except (
            KeyError,
            TypeError,
            ValueError,
            OSError,
            struct.error,
            Bus.DoesNotExist,
        ) as exc:
            raise CommandError(f"Invalid manifest or file: {exc}") from exc

    @transaction.atomic
    def ingest(self, path):
        m = json.loads(path.read_text(encoding="utf-8-sig"))
        bus = Bus.objects.get(registration=m["bus"])
        rev = m["revision"]
        require(
            re.fullmatch("[A-Za-z0-9_-]{1,50}", rev)
            and not bus.coachmedia_set.filter(revision=rev).exists(),
            "Use a new revision",
        )
        rights = m["rights"]
        require(
            m["verified"] is True
            and rights["localDisplay"] is True
            and all(
                str(rights[k] or "").strip()
                for k in ("contributor", "license", "source", "reviewer")
            ),
            "Missing rights or review",
        )
        captured = date.fromisoformat(m["captured"])
        require(captured <= date.today(), "Future capture date")
        seats = {s.number: s for s in bus.seat_set.all()}
        require(
            seats
            and len(m["seats"]) == len(seats)
            and {s["number"] for s in m["seats"]} == set(seats),
            "Survey all seat IDs",
        )
        files = {}
        seen = {}
        prefix = uuid.uuid4().hex

        def asset(name, kind="photo", number=None):
            f = (path.parent / name).resolve()
            require(
                f.is_relative_to(path.parent) and f.is_file(),
                f"Missing or unsafe file: {name}",
            )
            if kind == "scan":
                with f.open("rb") as stream:
                    magic, version, total, length, tag = struct.unpack(
                        "<4sIII4s", stream.read(20)
                    )
                    require(
                        magic == b"glTF"
                        and version == 2
                        and tag == b"JSON"
                        and total == f.stat().st_size
                        and f.suffix == ".glb",
                        "Invalid GLB",
                    )
                    scene = json.loads(stream.read(length))
                    require(
                        not any(
                            "uri" in item
                            for k in ("buffers", "images")
                            for item in scene.get(k, [])
                        ),
                        "Embed GLB resources",
                    )
                    names = {n.get("name") for n in scene["nodes"]}
                    require(
                        {"Roof", "Racks", *(s["mesh"] for s in m["seats"])} <= names,
                        "Missing GLB groups",
                    )
            else:
                with Image.open(f) as im:
                    require(
                        im.format in ["JPEG", "PNG", "WEBP"]
                        and f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"],
                        "Use JPEG, PNG or WebP",
                    )
                    if kind in ("panorama", "preview"):
                        require(im.width == im.height * 2, "Panorama must be 2:1")
                    digest = hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()
                    require(
                        digest not in seen or seen[digest] == number,
                        "Duplicate seat image",
                    )
                    seen[digest] = number
            files.setdefault(f, str(len(files)) + f.suffix.lower())
            return f"/media/{prefix}/{files[f]}"

        photos = []
        for p in m.get("photos", []):
            require(
                p["kind"] in ("front", "inside") and p["label"].strip(),
                "Missing photo label",
            )
            for key, points in p.get("markers", {}).items():
                require(
                    int(key) in seats and len(points) >= 3, "Invalid marker polygon"
                )
                for xy in points:
                    vector(xy, 2, 0, 1)
            photos.append(
                dict(
                    kind=p["kind"],
                    label=p["label"],
                    url=asset(p["file"]),
                    markers=p.get("markers", {}),
                )
            )
        scan = {k: asset(m[k], "scan") for k in ("scan", "mobile") if m.get(k)}
        if scan:
            require(
                "scan" in scan
                and len(set(s["mesh"] for s in m["seats"])) == len(seats),
                "Provide distinct mesh names",
            )
        media = CoachMedia.objects.create(
            bus=bus,
            revision=rev,
            photos=photos,
            scan=scan,
            captured=captured,
            rights=rights,
            verified=True,
        )
        counts = dict(panorama=0, scan=0, photo=0, unavailable=0)
        anchors = set()
        for s in m["seats"]:
            n = s["number"]
            seat = seats[n]
            require(
                (seat.row, seat.position) == (s["row"], s["position"]),
                f"Seat {n}: survey differs from bus",
            )
            vector(s["eye"], 3)
            vector([s["heading"], s["yaw"]], 2, -180, 180)
            require(
                20 <= s["fov"] <= 110 and tuple(s["eye"]) not in anchors,
                "Check eye or FOV",
            )
            anchors.add(tuple(s["eye"]))
            urls = {
                k: asset(s[k], k, n) if s.get(k) else ""
                for k in ("panorama", "preview", "photo")
            }
            source = (
                "panorama"
                if urls["panorama"]
                else "scan"
                if scan
                else "photo"
                if urls["photo"]
                else "unavailable"
            )
            counts[source] += 1
            pose = {k: s.get(k) for k in ["eye", "heading", "yaw", "fov", "mesh"]}
            view = SeatView(media=media, seat=seat, source=source, pose=pose, **urls)
            view.full_clean()
            view.save()
            self.stdout.write(f"{n:02}: {source}")
        target = settings.MEDIA_ROOT / prefix
        target.mkdir(parents=True)
        for f, name in files.items():
            shutil.copyfile(f, target / name)
        self.stdout.write(json.dumps(counts))
