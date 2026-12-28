import sys, time
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import motion as m
t0 = time.time()
mandi = [
    m.Hook("आज बड़वानी मंडी में कपास का भाव?", icon="🌾", sub="28 दिसंबर के भाव", beats=4),
    m.Table("बड़वानी मंडी भाव", [("कपास", "₹8,011"), ("प्याज", "₹1,600"), ("हरी मिर्च", "₹2,200"),
                                   ("आलू", "₹1,100"), ("टमाटर", "₹900"), ("पत्तागोभी", "₹800")],
            sub="₹ प्रति क्विंटल · Agmarknet"),
    m.Outro("रोज़ शाम 6:30 बजे मंडी भाव", beats=4),
]
sach = [
    m.Hook("कुत्ते के काटने पर पेट में 14 इंजेक्शन?", icon="🐕", sub="सच या झूठ?", beats=4),
    m.Stamp("झूठ!", sub="पुरानी बात है", beats=3),
    m.Bullets("सच यह है", ["अब बाँह में 4 से 5 टीके लगते हैं", "सरकारी अस्पताल में टीका मुफ़्त",
                           "घाव तुरंत 15 मिनट साबुन-पानी से धोएँ", "उसी दिन टीका लगवाएँ"], numbered=True),
    m.Outro("शेयर करें, गलतफहमी दूर करें", beats=4),
]
poll = [
    m.Hook("बड़वानी वालों, एक सवाल!", icon="🙋", beats=3),
    m.Poll("बड़वानी में घूमने की सबसे अच्छी जगह कौन सी?", ["नर्मदा घाट", "बावनगजा", "नागलवाड़ी", "सेंधवा किला"]),
    m.Outro("दोस्तों को टैग करो", beats=4),
]
for name, sc, th in [("mandi", mandi, "mandi"), ("sach", sach, "sach"), ("poll", poll, "poll")]:
    m.make(sc, th, f"/tmp/mo/{name}.mp4", seed=len(name))
    print(name, round(time.time() - t0), "s")
