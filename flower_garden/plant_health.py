"""Common ornamental-plant diseases and pests: deterministic game rules, not diagnosis advice."""

ISSUES = {
    "powdery_mildew": {"name":"白粉病","type":"disease","symptoms":["叶片出现白色粉状斑","叶片卷曲、光合能力下降"],"risk":"闷热、通风差、昼夜温差明显","treatment":"fungicide_sulfur","progress":2.2,"health_loss":0.035},
    "gray_mold": {"name":"灰霉病","type":"disease","symptoms":["花瓣或嫩叶出现褐色水渍斑","潮湿处出现灰色霉层"],"risk":"高湿、花叶长期潮湿、通风差","treatment":"fungicide_bio","progress":2.8,"health_loss":0.045},
    "leaf_spot": {"name":"叶斑病","type":"disease","symptoms":["叶片出现褐色或黑色斑点","病斑扩大后叶片黄化"],"risk":"高湿、叶面长时间潮湿","treatment":"fungicide_copper","progress":1.8,"health_loss":0.025},
    "root_rot": {"name":"根腐病","type":"disease","symptoms":["叶片萎蔫但盆土仍湿","根系褐变、植株生长停滞"],"risk":"长期积水、排水不良、土壤病原负荷高","treatment":"biofungicide_trichoderma","progress":3.0,"health_loss":0.055},
    "damping_off": {"name":"猝倒病","type":"disease","symptoms":["幼苗茎基部变细褐化","幼苗倒伏、根颈腐烂"],"risk":"幼苗期高湿、通风差、基质带菌","treatment":"biofungicide_trichoderma","progress":3.2,"health_loss":0.06},
    "aphids": {"name":"蚜虫","type":"pest","symptoms":["嫩梢和花苞聚集细小软体虫","叶片卷曲并出现黏性蜜露"],"risk":"嫩梢多、温暖、通风不足","treatment":"insecticidal_soap","progress":3.0,"health_loss":0.035},
    "spider_mites": {"name":"红蜘蛛（叶螨）","type":"pest","symptoms":["叶片出现密集失绿小点","叶背可见细网和微小螨体"],"risk":"高温、干燥、空气流动差","treatment":"miticide_soap","progress":3.5,"health_loss":0.04},
    "whiteflies": {"name":"白粉虱","type":"pest","symptoms":["触碰植株时有白色小虫飞起","叶背有若虫并伴随蜜露"],"risk":"温暖、植株密集、通风差","treatment":"insecticidal_soap","progress":2.8,"health_loss":0.03},
    "thrips": {"name":"蓟马","type":"pest","symptoms":["花瓣出现褪色擦伤状斑纹","嫩叶畸形、花苞受损"],"risk":"温暖干燥、花苞密集","treatment":"insecticidal_soap","progress":2.6,"health_loss":0.035},
    "fungus_gnats": {"name":"蕈蚊（小黑飞）","type":"pest","symptoms":["盆土表面有小型黑色飞虫","幼虫可能危害细根和幼苗"],"risk":"盆土长期潮湿、有机质丰富","treatment":"sticky_traps","progress":2.2,"health_loss":0.025},
}

TREATMENTS = {
    "fungicide_sulfur":"杀菌剂：硫制剂（白粉病）",
    "fungicide_bio":"生物杀菌剂（灰霉病）",
    "fungicide_copper":"广谱杀菌剂（叶斑病）",
    "biofungicide_trichoderma":"木霉菌生防制剂（根腐病/猝倒病）",
    "insecticidal_soap":"园艺杀虫皂（蚜虫/白粉虱/蓟马）",
    "miticide_soap":"叶螨防治剂（红蜘蛛）",
    "sticky_traps":"黄色粘虫板（白粉虱/蕈蚊监测与诱捕）",
}

def issue_risk(issue_id, weather, water, ventilation, soil_state, age_hours):
    humidity=float(weather.get("humidity",55))
    temp=float(weather.get("temperature",22))
    wet=max(0.0,(float(water)-65)/35)
    poor_air=max(0.0,(.7-float(ventilation))/.7)
    disease_load=float((soil_state or {}).get("disease_load",0))
    drainage=float((soil_state or {}).get("drainage",60))
    age_days=float(age_hours)/24
    if issue_id=="powdery_mildew": return min(55,max(0,(humidity-62)*.8+poor_air*18+(temp-20)*.5))
    if issue_id=="gray_mold": return min(65,max(0,(humidity-68)*1.25+wet*16+poor_air*18))
    if issue_id=="leaf_spot": return min(50,max(0,(humidity-70)*.9+wet*12+poor_air*10))
    if issue_id=="root_rot": return min(75,max(0,wet*32+max(0,(65-drainage))*.45+disease_load*.45-12))
    if issue_id=="damping_off": return min(60,max(0,(humidity-70)*.8+wet*18+poor_air*18+(18-age_days)*1.2)) if age_days<18 else 0
    if issue_id=="aphids": return min(45,max(0,(temp-17)*1.3+poor_air*12+(age_days>12)*8))
    if issue_id=="spider_mites": return min(60,max(0,(temp-22)*2+(58-humidity)*.65+poor_air*12))
    if issue_id=="whiteflies": return min(45,max(0,(temp-18)*1.4+poor_air*14+(age_days>15)*6))
    if issue_id=="thrips": return min(48,max(0,(temp-18)*1.1+(62-humidity)*.35+(age_days>20)*10))
    if issue_id=="fungus_gnats": return min(55,max(0,wet*24+(humidity-60)*.3+disease_load*.12))
    return 0.0

def advance_plant_health(conn, plant_id, age_hours, weather, water, soil_state, ventilation, health):
    """Daily deterministic outbreak/progression tick. Returns updated health."""
    day=int(age_hours//24)
    if day<=0 or age_hours%24!=0:
        return health
    try:
        active=conn.execute("SELECT * FROM plant_issues WHERE plant_id=? AND status='active' ORDER BY id",(plant_id,)).fetchall()
    except (AttributeError, TypeError):
        # Lightweight test/dry-run connections may not expose the issue table API.
        return health
    if active:
        for row in active:
            definition=ISSUES[row["issue_id"]]
            severity=min(100.0,float(row["severity"])+definition["progress"])
            health=max(0.0,health-definition["health_loss"]*(severity/40))
            conn.execute("UPDATE plant_issues SET severity=?,last_progress_day=? WHERE id=?",(severity,day,row["id"]))
        return health
    # A single deterministic roll per plant/day keeps offline replay reproducible.
    candidates=[]
    for issue_id,definition in ISSUES.items():
        risk=issue_risk(issue_id,weather,water,ventilation,soil_state,age_hours)
        roll=((plant_id*37+day*53+sum(ord(ch) for ch in issue_id)*7)%100)
        if risk>=18 and roll<risk:
            candidates.append((risk-roll,issue_id))
    if candidates:
        _,issue_id=max(candidates)
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?,?,?,18,'active',?,?)""",(plant_id,issue_id,ISSUES[issue_id]["type"],day,day))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
            (weather.get("timestamp",""),plant_id,"health_issue",f"发现{ISSUES[issue_id]['name']}；请检查症状并及时处理"))
    return health
