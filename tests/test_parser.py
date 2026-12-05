from studbook_scraper.parser import parent_relationships, parse_horse_page

SAMPLE_PAGE = """
<html>
  <head><title>Data Kuda - Contoh Anak</title></head>
  <body>
    <div class="summary-row">
      <span class="summary-item">Anak tercatat: 0</span>
      <span class="summary-item">Pejantan: <a href="?hid=101">Pejantan Contoh</a></span>
      <span class="summary-item">Induk: <a href="?hid=202">Induk Contoh</a></span>
    </div>
    <div class="meta-group meta-group-identity">
      <div class="meta-row">
        <span class="meta-label">Nama Kuda</span><span class="meta-value">Contoh Anak</span>
      </div>
      <div class="meta-row">
        <span class="meta-label">Tanggal Lahir</span><span class="meta-value">1 Januari 2020</span>
      </div>
      <div class="meta-row">
        <span class="meta-label">Jenis Kelamin</span><span class="meta-value">Jantan</span>
      </div>
      <div class="meta-row">
        <span class="meta-label">Trah</span><span class="meta-value">G3</span>
      </div>
      <div class="meta-row">
        <span class="meta-label">No. BRK</span><span class="meta-value">TEST-001</span>
      </div>
    </div>
  </body>
</html>
"""


def test_parse_horse_page_preserves_parent_ids_and_names() -> None:
    record = parse_horse_page(SAMPLE_PAGE, horse_id=303)

    assert record is not None
    assert record.name == "Contoh Anak"
    assert record.sire_id == 101
    assert record.sire_name == "Pejantan Contoh"
    assert record.dam_id == 202
    assert record.dam_name == "Induk Contoh"

    relationships = list(parent_relationships(record))
    actual_relationships = [
        (item.parent_id, item.parent_name, item.relationship_type) for item in relationships
    ]
    assert actual_relationships == [
        (101, "Pejantan Contoh", "sire"),
        (202, "Induk Contoh", "dam"),
    ]
