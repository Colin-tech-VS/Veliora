from crawler.storage import get_connection
# Données entièrement fictives (numéros réservés à la fiction).
R=[
 # prenom, nom, tel, email, adresse, surface, prix, prix_avant, titre, url, source, score, type, agence, dvf_m2, delta, verdict, label, jours
 ("Hélène","Roussel","06 39 98 12 40","h.roussel@exemple.fr","14 rue des Tilleuls, 92370 Chaville",118,795000,872000,"Maison 5 pièces avec jardin","https://www.pap.fr/annonces/demo-1","pap",87,"particulier",None,5900,14.2,"au_dessus","Au-dessus du marché",53),
 ("Marc","Delattre","06 39 98 27 15",None,"Chaville (92370)",67,389000,None,"Appartement T3 lumineux, balcon","https://www.paruvendu.fr/immobilier/vente/demo-2","paruvendu",74,"particulier",None,5650,2.8,"dans_marche","Dans le marché",31),
 (None,None,"01 99 00 41 22",None,"8 avenue de la Résistance, 92370 Chaville",24,168000,None,"Studio proche gare","https://www.lesiteimmo.com/acheter/demo-3","lesiteimmo",61,"particulier",None,6400,9.4,"au_dessus","Au-dessus du marché",12),
 ("Sophie","Bernard","06 39 98 55 02","s.bernard@exemple.fr","3 allée des Châtaigniers, 92370 Chaville",142,1090000,None,"Maison d'architecte 6 pièces","https://www.pap.fr/annonces/demo-4","pap",68,"particulier",None,6100,25.8,"au_dessus","Au-dessus du marché",76),
 (None,None,None,None,"Chaville (92370)",52,315000,329000,"T2 refait à neuf, rive droite","https://www.paruvendu.fr/immobilier/vente/demo-5","paruvendu",58,"agence","Cabinet Lemaire",5800,4.4,"dans_marche","Dans le marché",20),
 ("Julien","Carpentier","06 39 98 70 31",None,"27 rue du Coteau, 92370 Chaville",95,649000,None,"Maison de ville 4 pièces","https://www.lesiteimmo.com/acheter/demo-6","lesiteimmo",71,"particulier",None,6000,13.9,"au_dessus","Au-dessus du marché",44),
 (None,None,"01 99 00 63 80",None,"Chaville (92370)",81,468000,None,"Appartement T4 avec parking","https://www.paruvendu.fr/immobilier/vente/demo-7","paruvendu",49,"agence","Immobilière de l'Ouest",5700,1.4,"dans_marche","Dans le marché",9),
 ("Nadia","Benali","06 39 98 08 64","n.benali@exemple.fr","5 rue de la Source, 92370 Chaville",38,229000,None,"T2 dernier étage, vue dégagée","https://www.pap.fr/annonces/demo-8","pap",64,"particulier",None,6300,-4.3,"sous_marche","Sous le marché",5),
 (None,None,None,None,"Chaville (92370)",110,720000,None,"Maison 5 pièces, quartier calme","https://www.lesiteimmo.com/acheter/demo-9","lesiteimmo",45,"agence","iad France",5900,10.9,"au_dessus","Au-dessus du marché",3),
]
status=["nouveau","nouveau","nouveau","a_contacter","nouveau","contacte","nouveau","rdv","nouveau"]
with get_connection() as c:
    for i,r in enumerate(R):
        (fn,ln,tel,mail,addr,surf,prix,avant,titre,url,src,score,typ,ag,m2,delta,verdict,label,jours)=r
        c.execute("""INSERT INTO leads (first_name,last_name,phone,email,address,surface,price,previous_price,listing_title,source_url,source,mandate_score,score,type,listing_type,agency,dvf_median_m2,dvf_delta_pct,dvf_verdict,dvf_verdict_label,dvf_sample_count,dvf_commune,city,postcode,transaction_type,status,pipeline,agency_id,published_at,created_at,updated_at,missing_fields,price_change_count,last_price_change_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,42,'Chaville','Chaville','92370','vente',?,?,(SELECT id FROM agencies LIMIT 1),date('now',?),datetime('now',?),datetime('now'),'[]',?,?)""",
        (fn,ln,tel,mail,addr,surf,prix,avant,titre,url,src,score,score,typ,typ,ag,m2,delta,verdict,label,status[i],status[i],f"-{jours} day",f"-{min(jours,2) if i<5 else jours} day",1 if avant else 0,None))
    c.commit()
print("ok")
