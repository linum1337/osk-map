"""Guarded correction of four duplicate illustrations in the 4 December 2026 supplement."""
import json

_REPLACEMENTS = json.loads(r'''{
  "213454f0bf3287797bd1306d": [
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ad/FTTP_XS.jpg/500px-FTTP_XS.jpg",
    {
      "url": "https://upload.wikimedia.org/wikipedia/commons/6/68/Mobile_Network_Tower.jpg",
      "alt": "Мачта мобильной связи",
      "caption": [
        {
          "text": "Иллюстративное фото: "
        },
        {
          "text": "Samar PS / Wikimedia Commons",
          "url": "https://commons.wikimedia.org/wiki/File:Mobile_Network_Tower.jpg"
        },
        {
          "text": ", "
        },
        {
          "text": "CC BY-SA 4.0",
          "url": "https://creativecommons.org/licenses/by-sa/4.0/"
        },
        {
          "text": "."
        }
      ]
    }
  ],
  "151079467d81de5beb407d3f": [
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/d/dc/Optical_fibre_cable_reel_Finland.jpg/960px-Optical_fibre_cable_reel_Finland.jpg",
    {
      "url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/f/f1/Fibre-optic_cable_in_a_Telstra_pit.jpg/960px-Fibre-optic_cable_in_a_Telstra_pit.jpg",
      "alt": "Оптический кабель и оборудование для сварки в кабельном колодце",
      "caption": [
        {
          "text": "Иллюстративное фото: "
        },
        {
          "text": "Bidgee / Wikimedia Commons",
          "url": "https://commons.wikimedia.org/wiki/File:Fibre-optic_cable_in_a_Telstra_pit.jpg"
        },
        {
          "text": ", "
        },
        {
          "text": "CC BY-SA 2.5 AU",
          "url": "https://creativecommons.org/licenses/by-sa/2.5/au/"
        },
        {
          "text": "."
        }
      ]
    }
  ],
  "712d0551d5f8c293284534a0": [
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/2/2d/Optical_Splice_Enclosure.jpg/960px-Optical_Splice_Enclosure.jpg",
    {
      "url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/1/16/Trench_USA-fiber.jpg/960px-Trench_USA-fiber.jpg",
      "alt": "Траншея для прокладки оптического кабеля",
      "caption": [
        {
          "text": "Иллюстративное фото: "
        },
        {
          "text": "Paul Keleher / Wikimedia Commons",
          "url": "https://commons.wikimedia.org/wiki/File:Trench_USA-fiber.jpg"
        },
        {
          "text": ", "
        },
        {
          "text": "CC BY 2.0",
          "url": "https://creativecommons.org/licenses/by/2.0/"
        },
        {
          "text": "."
        }
      ]
    }
  ],
  "a0daff1fb79ec0e9594309be": [
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a7/CellTower.jpg/500px-CellTower.jpg",
    {
      "url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/8/85/Cell-Tower.jpg/960px-Cell-Tower.jpg",
      "alt": "Антенны базовой станции мобильной связи",
      "caption": [
        {
          "text": "Иллюстративное фото: "
        },
        {
          "text": "Justin Smith, кадрирование Chetvorno / Wikimedia Commons",
          "url": "https://commons.wikimedia.org/wiki/File:Cell-Tower.jpg"
        },
        {
          "text": ", "
        },
        {
          "text": "CC BY-SA 2.5",
          "url": "https://creativecommons.org/licenses/by-sa/2.5/"
        },
        {
          "text": "."
        }
      ]
    }
  ]
}''')

def refresh_images(db):
    """Update only a named article which still has exactly the original picture."""
    for article_id, (old_url, replacement) in _REPLACEMENTS.items():
        row = db.execute("SELECT data FROM industry_news WHERE id=?", (article_id,)).fetchone()
        if row is None:
            continue
        article = json.loads(row[0])
        images = article.get("images") or []
        if len(images) != 1 or images[0].get("url") != old_url:
            continue
        article["images"] = [replacement]
        db.execute(
            "UPDATE industry_news SET data=? WHERE id=? AND data=?",
            (json.dumps(article, ensure_ascii=False), article_id, row[0]),
        )
