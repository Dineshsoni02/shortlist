"""Word lists used by the extraction and redaction rules."""

import re


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


JOB_WORDS = _words("""
engineer developer programmer manager analyst nurse teacher tutor lecturer professor lead head
intern trainee associate executive officer consultant assistant director designer accountant
scientist architect administrator admin coordinator specialist supervisor technician clerk chef
cook advocate lawyer attorney solicitor paralegal representative operator driver writer editor
journalist researcher fellow partner founder president secretary receptionist cashier auditor
planner buyer surveyor inspector foreman mechanic electrician welder plumber therapist
physiotherapist pharmacist doctor physician surgeon resident counsellor counselor principal
trainer instructor strategist owner apprentice agent merchandiser superintendent steward
stewardess librarian translator photographer illustrator animator artist producer tester qa sre
devops cto ceo cfo coo vp tgt pgt prt fresher freelancer contractor bookkeeper sous commis barista
captain housekeeper custodian banker teller underwriter actuary economist statistician chemist
biologist geologist pilot staff volunteer warden matron midwife sister salesperson controller
generalist recruiter storekeeper teaching correspondent reporter columnist anchor presenter packer
loader helper incharge guard constable foreman forewoman machinist fitter turner operative labourer
laborer gardener tailor weaver potter carpenter painter mason roofer glazier courier rider conductor
guide interpreter stylist hairdresser beautician masseuse butcher baker fisherman farmer farmhand
farmworker grower agronomist veterinarian vet dentist optician optometrist radiographer paramedic
caregiver carer nanny au-pair childminder headteacher dean registrar provost postdoc postdoctoral
fellowship demonstrator examiner invigilator counsel magistrate notary broker dealer trader buyer
merchandising marketer marketeer copywriter videographer cameraman soundman choreographer dancer
musician drummer singer actor actress model salesman saleswoman salesgirl salesboy server waiter
waitress host hostess runner dishwasher porter bellboy bellhop concierge supervisor foreperson
dispatcher controller clerkship apprentice articled trainee analyst volunteer organizer organiser
campaigner evangelist minister priest pastor imam chaplain
""")

ORG_WORDS = _words("""
ltd limited pvt private inc llp llc plc corp corporation company co group holdings industries
enterprises solutions technologies technology tech systems software labs lab studio studios
services consultancy consulting associates partners bank hospital clinic nursing hotel resort
residency restaurant school college university institute academy vidyalaya vidyapeeth polytechnic
foundation trust society council board ministry department bureau agency works traders textiles
motors pharma pharmaceuticals healthcare health logistics infrastructure constructions builders
developers digital media publications press times bakery foods stores mart exports imports airlines
airways railways power energy insurance finance capital ventures gmbh sarl srl bv ag sa pty
payments collective chambers firm corporation mills estates realty infotech infra engineering
""")

TECH_WORDS = _words("""
ruby rails python java javascript typescript go golang rust swift kotlin scala julia perl r c sql
react angular vue node django flask fastapi spring jasmine crystal dart elixir haskell docker
kubernetes terraform ansible jenkins git github aws azure gcp linux excel word powerpoint tableau
figma sketch photoshop illustrator sap tally oracle salesforce selenium ruby jade pug stan maya
blender unity unreal flutter django pandas numpy pytorch tensorflow spark kafka redis postgres
mysql mongodb sage amber ember backbone swiftui opera delta iris
""")

# Names that are also everyday words. Finding one is not enough to call it a person.
WORD_NAMES = _words("""
grace joy faith hope rose ruby dev max will mark bill art page summer amber sunny pearl angel
jasmine julia jade crystal swift sandy chase grant drew pat rich frank ernest guy may june april
august dawn eve iris ivy lily olive violet daisy heather holly hazel melody harmony destiny charity
patience prudence victor christian bishop king price young long short brown green white black gray
grey baker cook carter mason smith taylor miller hunter fisher gardener major sterling silver gold
stone wood woods field banks bush rivers lake hill day love little good best power case cash chance
bell ball gene skip chip dale glen cliff forest robin jay drake lance miles penny sky star storm
rain sage basil ginger pepper candy honey cherry noble royal prince princess duke earl dean deacon
chancellor constable marshal judge lawyer parish church temple abbot pope monk nun gay moon sun
winter spring autumn march wednesday friday north south east west london paris sydney austin
florence chelsea brooklyn india asia china jordan israel georgia virginia carolina dakota montana
savannah madison lincoln washington jackson houston dallas denver phoenix orlando
kiran jyoti asha usha shanti prem daya karma surya chandra akash sagar ganga yamuna kaveri mani
moti heera tara neel megha varsha kamal kamala pushpa lata bharat bharti vidya gyan dhyan
bala raja rani maharaja nawab ram shyam star progress mercy blessing gift precious success comfort
sincere bravo earnest justice liberty lucky happy melon bright strong wise
""")

PLACES = _words("""
india haryana punjab rajasthan gujarat maharashtra goa karnataka kerala telangana odisha orissa
bihar jharkhand assam meghalaya manipur mizoram nagaland tripura sikkim uttarakhand chhattisgarh
delhi mumbai bombay kolkata calcutta chennai madras bengaluru bangalore hyderabad secunderabad pune
ahmedabad surat vadodara rajkot jaipur jodhpur udaipur kota lucknow kanpur varanasi agra noida
ghaziabad gurugram gurgaon faridabad meerut prayagraj allahabad chandigarh mohali ludhiana amritsar
jalandhar patiala shimla dehradun srinagar jammu ranchi jamshedpur patna gaya bhubaneswar cuttack
guwahati shillong imphal aizawl kohima agartala gangtok siliguri howrah durgapur asansol nagpur
nashik aurangabad solapur kolhapur thane indore bhopal gwalior jabalpur raipur bilaspur mysuru
mysore mangaluru mangalore hubli belagavi kochi cochin ernakulam kozhikode calicut thrissur kollam
kottayam thiruvananthapuram trivandrum coimbatore madurai tiruchirappalli trichy salem tirunelveli
vellore erode puducherry pondicherry visakhapatnam vizag vijayawada guntur tirupati nellore
warangal karimnagar panaji margao sonipat panipat rohtak karnal ambala hisar
pakistan karachi lahore islamabad bangladesh dhaka nepal kathmandu lanka colombo bhutan maldives
singapore malaysia penang indonesia jakarta bandung philippines manila cebu vietnam hanoi saigon
thailand bangkok myanmar yangon cambodia japan tokyo osaka kyoto korea seoul busan china beijing
shanghai shenzhen guangzhou taiwan taipei uae dubai abu sharjah qatar doha oman muscat kuwait
bahrain manama saudi riyadh jeddah egypt cairo alexandria morocco casablanca tunisia nigeria lagos
abuja ibadan kenya nairobi mombasa ghana accra kumasi uganda kampala tanzania ethiopia rwanda kigali
africa johannesburg durban pretoria uk england scotland wales ireland london manchester birmingham
leeds liverpool bristol edinburgh glasgow cardiff belfast dublin cork france paris lyon marseille
toulouse lille germany berlin munich hamburg frankfurt cologne stuttgart spain madrid barcelona
valencia seville portugal lisbon porto italy rome milan naples turin netherlands amsterdam rotterdam
utrecht belgium brussels antwerp switzerland zurich geneva austria vienna poland warsaw krakow
czechia prague hungary budapest romania bucharest greece athens turkey istanbul ankara ukraine kyiv
sweden stockholm norway oslo denmark copenhagen finland helsinki usa york california texas austin
seattle boston chicago denver atlanta miami dallas houston portland oregon phoenix philadelphia
canada toronto vancouver montreal ottawa calgary mexico guadalajara brazil paulo janeiro argentina
buenos chile santiago colombia bogota peru lima australia sydney melbourne brisbane perth adelaide
zealand auckland wellington
""")

DEMONYMS = _words("""
indian pakistani bangladeshi nepali nepalese bhutanese maldivian chinese japanese korean
vietnamese thai malaysian singaporean indonesian filipino filipina burmese cambodian taiwanese
american canadian mexican brazilian argentinian argentine chilean colombian peruvian british
english scottish welsh irish french german dutch belgian swiss austrian italian spanish portuguese
greek turkish polish czech hungarian romanian bulgarian ukrainian russian swedish norwegian danish
finnish icelandic egyptian moroccan tunisian algerian nigerian ghanaian kenyan ugandan tanzanian
ethiopian rwandan senegalese cameroonian ivorian tibetan colombian ecuadorian venezuelan cuban
jamaican serbian croatian slovak slovenian latvian lithuanian estonian georgian armenian kazakh uzbek
mongolian laotian sudanese somali congolese zambian namibian botswanan malian gambian yemeni libyan
palestinian guatemalan honduran salvadoran bolivian uruguayan paraguayan panamanian dominican haitian zimbabwean australian emirati saudi kuwaiti qatari omani bahraini lebanese
jordanian syrian iraqi iranian israeli afghan african european asian
""")

# Peoples, communities, castes, faiths and churches.
COMMUNITIES = DEMONYMS | _words("""
hindu hinduism muslim islam islamic christian christianity sikh sikhism buddhist buddhism jain
jainism parsi zoroastrian jewish judaism catholic protestant presbyterian baptist methodist lutheran
anglican pentecostal orthodox adventist evangelical shia sunni sufi ahmadi bahai atheist agnostic
sarna taoist shinto rastafarian coptic maronite druze
sc st obc ews oc bc mbc general nt sbc open brahmin kshatriya vaishya shudra dalit rajput jat maratha
kayastha bania yadav kurmi lingayat vokkaliga reddy kamma kapu nair ezhava nadar vanniyar thevar
mudaliar chettiar iyer iyengar vankar gurjar gujjar meena ahir patidar mahar chamar valmiki ramgarhia
adivasi scheduled caste tribe tribal backward class gorkha mizo khasi garo jaintia naga ao angami
sema kuki meitei bodo oraon santal santhal munda ho gond bhil kharia lepcha bhutia tamang sherpa
kashmiri tibetan punjabi bengali tamil telugu malayali marathi gujarati konkani tulu sindhi
yoruba igbo hausa fulani edo ijaw tiv zulu xhosa swazi sotho tswana venda ndebele shona kikuyu luo
luhya kalenjin kamba maasai akan ashanti ewe ga amhara oromo tigray somali hutu tutsi berber amazigh
arab arabic kurdish kurd pashtun baloch sinhalese malay javanese sundanese batak minangkabau balinese
chinese hokkien cantonese hakka hmong karen shan mon khmer kinh tagalog cebuano ilocano visayan
igorot roma romani sami basque catalan latino latina hispanic mestizo maori pacific islander black
white caucasian native aboriginal indigenous oci nri
roman baptised practising non faith religion citizen national citizenship passport holder by birth
""")

STREET = re.compile(
    r"\b(?:flat|house|h\.?\s?no|plot|door\s+no|d\.?\s?no|road|rd|street|st|nagar|colony|sector|lane|"
    r"gali|galli|marg|chowk|apartments?|apt|floor|phase|p\.?\s?o|post|dist(?:rict)?|taluka?|tehsil|"
    r"village|vill|avenue|ave|rue|drive|boulevard|blvd|near|opp(?:osite)?|behind|society|heights|"
    r"residency|enclave|vihar|puram|pura|wadi|bagh|mohalla|ward|layout|extension|cross|block|"
    r"p\.?\s?o\.?\s+box|c/o|b/h|vpo|tehsil|distt|chawl|manzil|grove|annexe|kalan|khurd|para|circle|d\.?no|qr\.?\s?no|old\s+no|new\s+no|ward\s+no|pin(?:\s?code)?|unit|suite|close|crescent|terrace|stra(?:ss|\u00df)e|calle|"
    r"via|jalan|jl|towers?|villa|bhavan|bhawan|niwas|nivas|illam|kunj|building|bldg)\b\.?",
    re.I,
)
POSTCODE = re.compile(
    r"\b(?:\d{3}\s\d{3}|\d{6}|\d{5}(?:-\d{4})?|[A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2}|[A-Z]\d[A-Z]\s\d[A-Z]\d)\b"
)
DEGREE = re.compile(
    r"(?<!\w)(?:b\.?\s?tech|m\.?\s?tech|b\.?\s?e|m\.?\s?e|b\.?\s?sc|m\.?\s?sc|b\.?\s?s|m\.?\s?s|b\.?\s?a|m\.?\s?a|"
    r"b\.?\s?com|m\.?\s?com|b\.?\s?ed|m\.?\s?ed|b\.?\s?arch|m\.?\s?arch|b\.?\s?des|m\.?\s?des|b\.?\s?eng|m\.?\s?eng|"
    r"b\.?\s?pharm|m\.?\s?pharm|b\.?\s?b\.?\s?a|m\.?\s?b\.?\s?a|b\.?\s?c\.?\s?a|m\.?\s?c\.?\s?a|ll\.?\s?b|ll\.?\s?m|ph\.?\s?d|"
    r"m\.?\s?phil|m\.?b\.?b\.?s|b\.?d\.?s|m\.?d|g\.?n\.?m|a\.?n\.?m|b\.?h\.?m|b\.?f\.?a|m\.?f\.?a|c\.?a|d\.?phil|a\.?\s?a|"
    r"m\.?s\.?w|b\.?s\.?w|m\.?p\.?t|b\.?p\.?t|b\.?b\.?m|m\.?d\.?s|m\.?s\.?n|b\.?s\.?n|a\.?d\.?n|b\.?a\.?ms|b\.?h\.?ms|b\.?v\.?sc|d\.?pharm|d\.?el\.?ed|n\.?t\.?c|n\.?v\.?q|hnd|hnc|pg\s+diploma|pgdm|pgce|plus\s+two|matric|craft\s+course|licenciatura|licentiate|laurea|magister|diplom|maestr[i\u00ed]a|t[e\u00e9]cnic[oa]|ingenier[oa]|ii\s+puc|waec|wassce|ssce|kcse|o[- ]levels?|h\.s\.c|s\.s\.c|s\.s\.l\.c|bachillerato|ged|jaiib|bachelors?|masters?|doctorate|diploma|associate\s+degree|postgraduate|post\s+graduate|graduate|"
    r"degree|certificate|licence|senior\s+secondary|higher\s+secondary|secondary|intermediate|matriculation|"
    r"class\s+(?:x|xii|10|12)(?:th)?|10\s?\+\s?2|(?:10|12)th|hsc|ssc|sslc|puc|iti|a[- ]levels?|gcses?|"
    r"high\s+school\s+diploma|abitur|baccalaur[e\u00e9]at|foundation)(?!\w)\.?",
    re.I,
)
SCHOOL = re.compile(
    r"\b(?:universit\w+|institut\w+|college|school|academy|board|vidyalaya|vidyapeeth|polytechnic|"
    r"ecole|\u00e9cole|cbse|icse|iit|nit|iiit|faculty|conservat\w+|seminary|centre|center|campus)\b",
    re.I,
)


def tokens(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[^\W\d_]+", text)]


def is_job_title(text: str) -> bool:
    return any(w in JOB_WORDS for w in tokens(text))


def is_organisation(text: str) -> bool:
    return any(w in ORG_WORDS for w in tokens(text)) or "&" in text
