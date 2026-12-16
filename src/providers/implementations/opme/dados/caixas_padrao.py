"""v18.59 — as caixas padrão da Hemodinâmica, transcritas dos formulários em papel.

Camila (30/11/2026): "é usar o mesmo robô de RM de OPME para medicamento e
material hospitalar (...) a ideia é disponibilizar a lista desses materiais e a
farmácia colocar a quantidade que cada material foi utilizado (...) nesse caso
não se preocupa com o lote escolhido. pode ser qualquer um. o importante é a
quantidade."

Isto aqui é só a CARGA INICIAL. A lista vive no banco e é editável pela tela
(Farmácia → Caixas padrão): código, descrição, cota e ordem. Mudou a cota ou
entrou material novo, ela mesma altera — sem versão nova do sistema. Esta carga
só roda uma vez, quando a caixa ainda não existe; depois ela nunca sobrescreve
o que foi editado.

Fonte: os dois formulários do Núcleo Integrado de Dispensação Imagem (EBSERH /
HC-UFPE), fotografados em 30/11/2026:

  1. "Formulário para dispensação CAIXA PADRÃO VASCULAR DA HEMODINÂMICA"
  2. "Formulário para dispensação de MEDICAÇÕES PARA ANESTESIA DA HEMODINÂMICA"
  3. "Formulário para dispensação CAIXA PADRÃO CARDIOLOGIA DA HEMODINÂMICA"
     (fotografado em 09/12/2026)

v18.68 — Camila (09/12/2026): "tem duas listas de dispensação, uma caixa padrão
vascular e outra cardiologia"; e "tanto na vascular quanto na cardiologia tem
medicamentos, preciso que transfira os itens de medicamento para a caixa de
medicamentos anestesia, mas que fique segregados (medicamento geral e
anestesia)".

Então as caixas de material ficaram só com material, e TODO medicamento vive
numa caixa só, dividida em duas seções (`secao`): "Geral" — o que vinha dos
formulários de vascular e cardiologia — e "Anestesia". A RM de medicamento
continua sendo uma só, somando o código repetido nas duas seções.

`controlado` marca os itens que aparecem destacados no 2º formulário, que tem
cabeçalho de "Requisição de Entorpecentes". Eles entram na mesma RM (decisão da
Camila, 30/11/2026); a marca serve para a tela listá-los à parte, para a
requisição em papel que precisa de assinatura do médico.
"""

VASCULAR = "Caixa padrão vascular da Hemodinâmica"
CARDIOLOGIA = "Caixa padrão cardiologia da Hemodinâmica"
ANESTESIA = "Medicações para anestesia da Hemodinâmica"

# As duas seções da caixa de medicamentos.
SECAO_GERAL = "Geral"
SECAO_ANESTESIA = "Anestesia"

# (código AGHU, descrição, cota, grupo, controlado, seção)
CAIXAS: dict[str, list[tuple]] = {
    VASCULAR: [
        ("101118", "AGULHAS 13X4,5", 2, "Material", False, ""),
        ("101120", "AGULHAS 25X7", 7, "Material", False, ""),
        ("103348", "AGULHAS 40X12", 8, "Material", False, ""),
        ("88605", "CAPA P/ ANGIOGRÁFICO/123676", 1, "Material", False, ""),
        ("79945", "CAPA P/ USG", 1, "Material", False, ""),
        ("95373", "CAPOTES DESCARTÁVEIS", 4, "Material", False, ""),
        ("24429", "CATETER DE OXIGÊNIO", 1, "Material", False, ""),
        ("21166", "ELETRODO", 5, "Material", False, ""),
        ("95214", "COMPRESSA CIRÚRGICA", 6, "Material", False, ""),
        ("107207", "EQUIPO DE SORO MACROGOTAS", 4, "Material", False, ""),
        ("20107", "ESPARADRAPO", 1, "Material", False, ""),
        ("87549", "EXTENSÃO DE BOMBA", 2, "Material", False, ""),
        ("34437", "EXTENSOR DE EQUIPO DE 120CM", 4, "Material", False, ""),
        ("25830", "EXTENSOR DE EQUIPO DE 60CM", 4, "Material", False, ""),
        ("23833", "GAZE", 15, "Material", False, ""),
        ("107364", "JELCO Nº 18G X 45MM", 2, "Material", False, ""),
        ("107363", "JELCO Nº 20G X 45MM", 2, "Material", False, ""),
        ("101691", "JELCO Nº 22G X 45MM", 2, "Material", False, ""),
        ("101692", "JELCO Nº 24G X 45MM", 2, "Material", False, ""),
        ("90632", "KIT CIRÚRGICO DESCARTÁVEL", 1, "Material", False, ""),
        ("89820", "LÂMINA DE BISTURI Nº 11", 1, "Material", False, ""),
        ("29223", "LÁTEX", 2, "Material", False, ""),
        ("85656", "LUVAS ESTÉREIS 6,5", 5, "Material", False, ""),
        ("22137", "LUVAS ESTÉREIS 7,0", 5, "Material", False, ""),
        ("22115", "LUVAS ESTÉREIS 7,5", 5, "Material", False, ""),
        ("22126", "LUVAS ESTÉREIS 8,0", 2, "Material", False, ""),
        ("21905", "MICROPORE", 1, "Material", False, ""),
        ("89798", "FITA CARDÍACA", 1, "Material", False, ""),
        ("89287", "FIO ALGODÃO Nº 0", 1, "Material", False, ""),
        ("89327", "FIO DE SUTURA NYLON Nº 3,0", 2, "Material", False, ""),
        ("89378", "FIO DE SUTURA NYLON Nº 4,0", 2, "Material", False, ""),
        ("89341", "FIO DE SUTURA VICRYL Nº 0", 2, "Material", False, ""),
        ("109247", "FIO DE SUTURA MONOCRYL Nº 3", 1, "Material", False, ""),
        ("400903", "FIO DE SUTURA VICRYL Nº 3", 1, "Material", False, ""),
        ("87828", "SERINGA DE BOMBA", 1, "Material", False, ""),
        ("22771", "SERINGAS LUER SLIP 20ML", 4, "Material", False, ""),
        ("88896", "SERINGAS LUER LOCK 20ML", 4, "Material", False, ""),
        ("20162", "SERINGA LUER LOCK 10ML", 10, "Material", False, ""),
        ("400332", "SERINGA LUER SLIP 10ML", 10, "Material", False, ""),
        ("92024", "SERINGA LUER LOCK 05ML", 10, "Material", False, ""),
        ("401101", "SERINGA LUER SLIP 05ML", 5, "Material", False, ""),
        ("400331", "SERINGAS LUER SLIP 3ML", 5, "Material", False, ""),
        ("20210", "SERINGAS LUER LOCK 3ML", 5, "Material", False, ""),
        ("88991", "TORNEIRINHA 3 VIAS LUER LOCK", 3, "Material", False, ""),
    ],
    CARDIOLOGIA: [
        ("101118", "AGULHAS 13X4,5", 2, "Material", False, ""),
        ("101120", "AGULHAS 25X7", 7, "Material", False, ""),
        ("103348", "AGULHAS 40X12", 8, "Material", False, ""),
        ("88605", "CAPA P/ ANGIOGRÁFICO/123676", 1, "Material", False, ""),
        ("79945", "CAPA P/ USG", 1, "Material", False, ""),
        ("95373", "CAPOTES DESCARTÁVEIS", 4, "Material", False, ""),
        ("24429", "CATETER DE OXIGÊNIO", 1, "Material", False, ""),
        ("21166", "ELETRODO", 5, "Material", False, ""),
        ("95214", "COMPRESSA CIRÚRGICA", 6, "Material", False, ""),
        ("107207", "EQUIPO DE SORO MACROGOTAS", 4, "Material", False, ""),
        ("20107", "ESPARADRAPO", 1, "Material", False, ""),
        ("87549", "EXTENSÃO DE BOMBA", 2, "Material", False, ""),
        ("34437", "EXTENSOR DE EQUIPO DE 120CM", 4, "Material", False, ""),
        ("25830", "EXTENSOR DE EQUIPO DE 60CM", 4, "Material", False, ""),
        ("23833", "GAZE", 15, "Material", False, ""),
        ("107364", "JELCO Nº 18G X 45MM", 2, "Material", False, ""),
        ("107363", "JELCO Nº 20G X 45MM", 2, "Material", False, ""),
        ("101691", "JELCO Nº 22G X 45MM", 2, "Material", False, ""),
        ("101692", "JELCO Nº 24G X 45MM", 2, "Material", False, ""),
        ("90632", "KIT CIRÚRGICO DESCARTÁVEL", 1, "Material", False, ""),
        ("89820", "LÂMINA DE BISTURI Nº 11", 1, "Material", False, ""),
        ("29223", "LÁTEX", 2, "Material", False, ""),
        ("85656", "LUVAS ESTÉREIS 6,5", 5, "Material", False, ""),
        ("22137", "LUVAS ESTÉREIS 7,0", 5, "Material", False, ""),
        ("22115", "LUVAS ESTÉREIS 7,5", 5, "Material", False, ""),
        ("22126", "LUVAS ESTÉREIS 8,0", 2, "Material", False, ""),
        ("21905", "MICROPORE", 1, "Material", False, ""),
        ("87828", "SERINGA DE BOMBA", 1, "Material", False, ""),
        ("88896", "SERINGAS LUER LOCK 20ML", 5, "Material", False, ""),
        ("22771", "SERINGAS LUER SLIP 20ML", 5, "Material", False, ""),
        ("20162", "SERINGA LUER LOCK 10ML", 10, "Material", False, ""),
        ("400332", "SERINGA LUER SLIP 10ML", 10, "Material", False, ""),
        ("92024", "SERINGA LUER LOCK 05ML", 10, "Material", False, ""),
        ("401101", "SERINGA LUER SLIP 05ML", 5, "Material", False, ""),
        ("400331", "SERINGAS LUER SLIP 3ML", 5, "Material", False, ""),
        ("20210", "SERINGAS LUER LOCK 3ML", 5, "Material", False, ""),
        ("88991", "TORNEIRINHA 3 VIAS LUER LOCK", 3, "Material", False, ""),
        ("89130", "TRANSDUTOR DE PRESSÃO", 1, "Material", False, ""),
    ],
    ANESTESIA: [
        # ---- seção GERAL: o que vinha dos formulários de vascular e cardiologia ----
        # (v18.68) O contraste é diferente em cada formulário, então são duas linhas.
        ("88", "ÁGUA DESTILADA 10ML", 5, "Medicamento", False, SECAO_GERAL),
        ("92645", "ÁLCOOL 70% (100 ML)", 1, "Medicamento", False, SECAO_GERAL),
        ("404925", "CONTRASTE NÃO IÔNICO 300mg 50ML", 6, "Medicamento", False, SECAO_GERAL),
        ("92664", "CLOREXIDINA DEGERMANTE 2% (100ML)", 1, "Medicamento", False, SECAO_GERAL),
        ("92948", "CLOREXIDINA ALCOÓLICA 0,2% (100ML)", 1, "Medicamento", False, SECAO_GERAL),
        ("3464", "HEPARINA 25.000 UI/5ML FRA", 1, "Medicamento", False, SECAO_GERAL),
        ("1729", "LIDOCAÍNA 2% 30G GEL TÓPICO", 1, "Medicamento", False, SECAO_GERAL),
        ("1707", "LIDOCAÍNA 2% S/ ADRENALINA", 2, "Medicamento", False, SECAO_GERAL),
        ("92460", "SORO FISIOLÓGICO 0,9% 1000ML", 1, "Medicamento", False, SECAO_GERAL),
        ("91509", "SORO FISIOLÓGICO 0,9% 500ML", 2, "Medicamento", False, SECAO_GERAL),
        ("91508", "SORO FISIOLÓGICO 0,9% 250ML", 2, "Medicamento", False, SECAO_GERAL),
        ("90992", "SORO FISIOLÓGICO 0,9% 100ML", 2, "Medicamento", False, SECAO_GERAL),
        ("91512", "SORO GLICOSADO 5% 500ML", 1, "Medicamento", False, SECAO_GERAL),
        ("91515", "SORO RINGER LACTATO 500ML", 2, "Medicamento", False, SECAO_GERAL),
        ("404957", "CONTRASTE NÃO IÔNICO 350MG 100ML", 4, "Medicamento", False, SECAO_GERAL),
        ("6953", "NITROGLICERINA 50MG/10ML", 1, "Medicamento", False, SECAO_GERAL),
        # ---- seção ANESTESIA: o formulário de medicações para anestesia ----
        ("1070", "ADRENALINA", 5, "Medicamento", False, SECAO_ANESTESIA),
        ("88", "ÁGUA DESTILADA", 10, "Medicamento", False, SECAO_ANESTESIA),
        ("2380", "ALFENTANILA", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("292", "ATROPINA", 10, "Medicamento", False, SECAO_ANESTESIA),
        ("339", "BICARBONATO DE SÓDIO", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("3500", "BUPIVACAÍNA ISOBÁRICA", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("408", "BUPIVACAÍNA S/ VASO", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("394", "BUPIVACAÍNA C/ VASO", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("419", "BUPIVACAÍNA + GLICOSE 8%", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("2915", "CLORPROMAZINA 5MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("5905", "CLONIDINA AMP", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("85805", "CETOPROFENO", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("521", "CEFAZOLINA", 4, "Medicamento", False, SECAO_ANESTESIA),
        ("121459", "DEXTROCETAMINA 50MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("4752", "DROPERIDOL 2,5MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("4876", "DEXAMETASONA AMP", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("871", "DIAZEPAM 10MG/ML AMP", 2, "Medicamento", True, SECAO_ANESTESIA),
        ("92524", "DIMENIDRINATO", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("984", "DIPIRONA AMP", 4, "Medicamento", False, SECAO_ANESTESIA),
        ("2802", "ETOMIDATO 2MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("2530", "EFEDRINA", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("4763", "ETILEFRINA", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("1220", "FENTANIL 0,0785 MG/ML FA 10ML", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("4901", "FUROSEMIDA", 2, "Medicamento", False, SECAO_ANESTESIA),
        ("1274", "FLUMAZENIL 0,1MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("1434", "HALOPERIDOL 5MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("6374", "HIDROCORTISONA 500MG", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("3464", "HEPARINA FA", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("1503", "HIDROCORTISONA 100MG", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("1718", "LIDOCAÍNA C/ VASO", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("1707", "LIDOCAÍNA S/ VASO 5ML", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("33375", "METOPROLOL", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("1922", "MIDAZOLAM AMP 15mg/3ML", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("32961", "MIDAZOLAM AMP 50mg/10ML", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("1037", "MIDAZOLAM AMP 5mg/5ML", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("7888", "MORFINA 0,2MG AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("940", "MORFINA 10MG/ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("1966", "NEOSTIGMINA", 10, "Medicamento", False, SECAO_ANESTESIA),
        ("1944", "NALOXONA 0,4MG/ML AMP", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("2733", "ONDANSETRONA", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("2369", "PROTAMINA", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("2358", "PROPOFOL 1% 10MG/ML FA", 2, "Medicamento", True, SECAO_ANESTESIA),
        ("2540", "SUXAMETÔNIO", 2, "Medicamento", True, SECAO_ANESTESIA),
        ("7298", "SUFENTANILA 7,5MCG/2ML AMP", 1, "Medicamento", True, SECAO_ANESTESIA),
        ("32349", "ROPIVACAÍNA", 1, "Medicamento", False, SECAO_ANESTESIA),
        ("3227", "TRAMADOL 100 MG/ML AMP", 2, "Medicamento", True, SECAO_ANESTESIA),
        ("4082", "OMEPRAZOL 40mg", 1, "Medicamento", False, SECAO_ANESTESIA),
    ],
}
