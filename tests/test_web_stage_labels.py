from datetime import datetime, timezone

from flower_garden import dashboard, db, human_web


def test_dashboard_renders_stage_labels_in_compact_cards(tmp_path):
    stages={"seed":"种子期","germination":"萌发期","seedling":"幼苗期","vegetative":"生长期",
            "bud":"花苞期","budding":"花苞期","flowering":"开花期","post_flowering":"花后恢复期",
            "dormancy":"休眠期","senescence":"衰老期","dead":"已枯萎","legacy_unknown":"未知阶段"}
    now=datetime.now(timezone.utc)
    with db.using_database(tmp_path/"stages.sqlite3"):
        db.init_db()
        with db.connect() as conn:
            for index,stage in enumerate(stages):
                pot=conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm)
                    VALUES('pot_small',2,2,100,225,?,0)""",(index*15,)).lastrowid
                conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,stage,alive)
                    VALUES('marigold',?,?,?,?,?)""",(pot,now.isoformat(),now.isoformat(),stage,int(stage!="dead")))
            html=dashboard.render(conn,garden_time=now)
            assert 'id="compact-pots"' in html
            for code,label in stages.items():
                assert f'class="stage">{label}</span>' in html
                assert f'class="stage">{code}</span>' not in html
            assert conn.execute("SELECT count(*) FROM plants WHERE stage='bud'").fetchone()[0]==1


def test_advanced_operation_localizes_visible_enums():
    html=human_web.display({"stage":"bud","next_stage":"rest","status":"empty_tank"})
    for label in ("花苞期","复壮","水箱缺水"):
        assert f"<dd>{label}</dd>" in html
