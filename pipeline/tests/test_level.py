from iwpipe.level import classify_level


def test_college_open_at_a_university():
    assert classify_level("Hurst Invitational", "Mercyhurst University") == "college"
    assert classify_level("Clarion Open", "Clarion University") == "college"
    assert classify_level("NCAA Regional Duals", "") == "college"


def test_youth_events_at_a_university_stay():
    assert classify_level("Falcon Frenzy Takedown Tournament", "Messiah University") is None
    assert classify_level("Harold Winshel Memorial Round Robin", "Bucks County Community College",
                          "BANTAM 8 and under, HIGH SCHOOL 18 and under") is None


def test_high_school_gym_is_not_college():
    assert classify_level("Trinity Belt Brawl", "Trinity High School") is None
    assert classify_level("Lebanon Wrestling Tournament", "Lebanon High School") is None


def test_adult_opens_are_not_youth():
    assert classify_level("2026 Griffin Open Mens", "Lamar Dixon Expo Center") == "adult"
    assert classify_level("Yukon Boys Open", "Yukon High School") is None


def test_dual_meets():
    from iwpipe.level import is_dual

    # Any "@" or "vs" in the name (Brock, 2026-11-02).
    for name in ("Alta @ Bountiful", "Arroyo  (El Monte) @ Alhambra  (Alhambra)",
                 "Oswego (H.S.) @ Oswego (East)", "IGHSAU 2A Reg. Duals 1 @", "@ West Iredell",
                 "Tri @NW and Page", "* @ St Francis Episcopal School",
                 "Imperial Valley vs Santa Ana", "Santa Ana College vs. Imperial Valley College",
                 "Air Force VS Army", "Marion JH Boys Dual-vs-BC & Indee"):
        assert is_dual(name), name
    for name in ("Tobin Duals", "PIAA Interscholastic Duals", "Testa Memorial Duals",
                 "Vsevolod Memorial Open", "Davis Classic"):
        assert not is_dual(name), name


def test_a_qualifier_at_its_host_is_not_a_dual():
    """Names from the 2026-12-21 FloWrestling listing (Brock, 2026-12-21)."""
    from iwpipe.level import is_dual, off_by_name

    for name in ("IHSA Girls Regional @Canton", "IHSA 3A Boys Sectional @Joliet (Central)",
                 "2A IHSA Boys Sectional @Mahomet", "IGHSAU 2A Regional @ Osage",
                 "IHSAA 1A District 12 @ Riverside", "Iowa AAU NE District 3 @ Dike",
                 "Occoquan Regionals @ Robinson", "JV Districts @'Justice HS", "IGHSAU 1A Reg. 1 @"):
        assert not is_dual(name), name
        assert not off_by_name(name), name
    # A school named Regional or District, a meet inside a district, a "vs".
    for name in ("Buena Regional @ Oakcrest", "Shore Regional @ Manalapan", "Matawan Reg @ Old Bridge",
                 "Central Regional/Lacey Township @ Lakewood", "Northern Valley Regional (Demarest) HS @ West Milford Township",
                 "Laurens District 55 HS @ Greenwood", "Warren County @ Brentsville District",
                 "District Duals @ Annandale", "IHSA 1A Team Sectional @TBA 2", "IGHSAU 2A Reg. Duals 1 @", "Region 1AA @ Crescent", "Lake Region @ Bartow Senior",
                 "@ South Aiken Region vs Aiken & Midland Valley", "IHSA Regional vs Canton @ Pekin"):
        assert is_dual(name), name


def test_placeholders():
    from iwpipe.level import is_placeholder

    assert is_placeholder("CANCELLED 2026 MWP Vision Quest")
    assert is_placeholder("NO")
    assert not is_placeholder("IHSA 1A Regional 4")
    assert not is_placeholder("Northwest Bigfoot Battle")
    assert not is_placeholder("Takedown in the Den")


def test_listings_an_organizer_marked_for_deletion_are_placeholders():
    from iwpipe.level import is_placeholder

    for name in ("delete", "Delete Delete Delete", "Bobcat JV-Delete", "Cougar Open- Delete",
                 "2026 Atomic Winter - Delete", "STP Hold - Please Set Invisible", "RS Dual Test"):
        assert is_placeholder(name), name
    for name in ("Stranglehold Classic", "Testa Memorial Duals", "Contest of Champions", "Hold the Line Open"):
        assert not is_placeholder(name), name


def test_tba_venue_is_a_note_not_a_skip():
    from iwpipe.level import venue_is_tba

    assert venue_is_tba("TBA, TBA, TBA, IL TBA")
    assert not venue_is_tba("Elizabethtown Area High School, 600 East High Street, Elizabethtown, PA 17022")


def test_invite_counts_like_invitational():
    assert classify_level("Millikin Invite", "Millikin University") == "college"


def test_school_and_youth_associations_are_youth_even_at_a_college():
    """The routine once flagged these as college or adult on venue and name alone."""
    assert classify_level("CVYWA Bill Musick Jr. Invite 26(TOCQ)", "Fresno City College") is None
    assert classify_level("NCHSAA Women`s 6A East Regional", "TBA") is None
    assert classify_level("GHSA Traditional State Championships", "Macon Coliseum") is None
    assert classify_level("PIAA Interscholastic Duals", "Giant Center") is None
    # Still college and adult.
    assert classify_level("Millikin Invite", "Millikin University") == "college"
    assert classify_level("Falcon Open Men- Amateur", "Park City Arena") == "adult"


def test_grade_school_events_at_a_college_are_youth():
    """OAC Grade School State Duals met at Heidelberg University and was
    skipped as college; Brock let it back in on 2026-11-09."""
    assert classify_level("OAC Grade School State Duals 2025-26", "Heidelberg University") is None
    assert classify_level("St. Joe Grammar School Duals", "Saint Joseph's University") is None
    assert classify_level("Primary School Open", "Rowan College") is None
    assert classify_level("5th Grade Invitational", "Lycoming College") is None
    assert classify_level("Grades 3-6 Duals", "Lock Haven University") is None
    assert classify_level("Gradeschool Open", "Heidelberg University") is None
    assert classify_level("Grade-School Duals", "Heidelberg University") is None
    assert classify_level("8th-Grade Invitational", "Lycoming College") is None
    # A college open at a college stays college.
    assert classify_level("Heidelberg Open", "Heidelberg University") == "college"
    assert classify_level("OAC Duals", "Heidelberg University") == "college"


def test_invitationals():
    from iwpipe.level import is_invitational

    # Every one, however it is spelled or shortened (Brock, 2026-12-01).
    for name in ("Hurst Invitational", "Falcon JV Invite", "Area Invitationals", "Holiday Invites",
                 "2026 Findlay Inv. Girls JH", "SA Rough Rider Boys Inv", "Duane Harney Invit. Beg/Int Only",
                 "Larry Owings Boys Inviational", "Cobb County Women`s Invitaional",
                 "2026 Kevin Curtis Invitiational [MA]", "Lafayette Lion Pride Invational",
                 "Saints Takedown Kings Invitatonal", "Kingfisher High School Pool Incivte"):
        assert is_invitational(name), name
    for name in ("Invitation to Wrestle Open", "Tobin Duals", "Invicta Open", "Invincible Classic", "National Investors Cup",
                 "Irvine Novice", "", None):
        assert not is_invitational(name), name


def test_small_meets():
    """Names from the December 2026 listing."""
    from iwpipe.level import is_small_meet

    for name in ("Gravette Tri", "Tri-meet", "TriMeet Lonoke & Southside", "Winner Triangular", "Regional Quad",
                 "Buffalo State Tri-meet", "Davie County Tri - Lake Norman, UCA", "Wilson tri West Morgan/Rogers",
                 "EBF Conference Quad", "Hickory Quint", "Home Duals", "Brewer Home Dual 2", "EL Home Meet 1/6",
                 "Connetquot Double Dual Meet", "Dual with Mattoon and Urbana", "Pope Senior Night"):
        assert is_small_meet(name), name
    for name in ("Tri-State 2026", "2027 NH Tri-County Championships", "Tri-Valley Tussle", "Tri-Rivers Conference Boys",
                 "Quad City Seven Conference", "Quad States Duals", "Tri-States Duals", "Super-Quad",
                 "Sweet Home Duals", "Sweet Home Girls Duals", "Catholic Super Quad", "SCN Girls Mega Quad", "Logan co Quads",
                 "Porter Quads Tournament", "Trinity Duals", "Triton Tussle", "Tobin Duals", "PIAA D9 Dual Meet Championship",
                 "Senior Night Dual Tournament", "Home Alone Christmas Round Robin", "2026 Knoxville Boys JV Tournament", ""):
        assert not is_small_meet(name), name


def test_a_name_that_is_only_a_list_of_schools_is_a_small_meet():
    """Names from the 2026-12-21 FloWrestling listing (Brock, 2026-12-21)."""
    from iwpipe.level import is_small_meet

    for name in ("Gilbert, Bondurant-Farrar, Carlisle", "Gilbert, Bondurant-Farrar, Carlisle JV",
                 "Fort Cherry, Hampton and Elizabeth Forward", "Bogan and Curie and Kennedy", "AW/CL/Boone",
                 "Rolla/Seckman/Nixa", "PCA/Stanhope", "West Lyon / Sioux Center / Sheldon", "Moody, Tuscaloosa Co., & Shelby Co.",
                 "DSA and North Carolina School of Math and Science", "(Woodbridge, Rahway , Marlboro , New Brunswick)",
                 "Belfast Hosts: Caribou, Gardiner, Messalonskee", "Poky/Hillcrest/Shelley Girls"):
        assert is_small_meet(name), name
    for name in ("26/27 TNAAU Soddy Daisy Beginner", "MHSA Girls B/C Western Divisional", "Kilo Boys 1/14/27",
                 "A/AA State Individuals", "Beauty and the Beast",
                 "Langley & Yorktown",   # two names and an "&": a meet, but so is "Hammer & Anvil"
                 "WTC/SPVA/MAC/PAC 27", "AW/CL/BH",   # initials alone: four conferences, or three schools
                 "Soldier Salute, Coralville", "Midlands, Day 1", "East/West All-Star",
                 "Fort Zumwalt West Fr/So", "Nathan Hale HS / JH", "Will Rogers HS/JH", "Lincoln Var/JV",
                 "Lincoln Fresh/Soph", "Middle School/High School Lincoln",
                 "Hammer & Anvil", "Lads and Lases", "2nd Annual Triton Tussle (Boys & Girls)",
                 "Iron Maiden/Jr.Iron Maiden", "NorthMasonWinterClassic/HawkinsMemorial", "FHSAA Girls 1A D1, FL",
                 "Grandview M/M Girls", "P.C.A.L. VARSITY BOYS/GIRLS", "1st & 2nd Round of Playoofs",
                 "District1, 6-way", "Junior SuperChamps Frosh/Soph Nogales", "Rock & Roll Rumble", "Thunder & Lightning Duals",
                 "Hoppel & Sons Classic", "King & Queen of the Mat", "Black and Blue Brawl", "North/South Challenge",
                 "Powerade", "Escape the Rock", "Lincoln Tournament", "Tom Lewis Classic", ""):
        assert not is_small_meet(name), name
