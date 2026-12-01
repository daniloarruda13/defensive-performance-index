# DPI reconstruction equations

All z scores use the centers and population SDs in pls_sem_indicator_scaling.csv.

C1 = -0.3198 * z(Pressing direction: inside (count per 90 match-min)) + 1.5750 * z(Pressing direction: outside (count per 90 match-min)) - 0.5595 * z(Team pushing on (count per 90 match-min))

C2 = 1.5721 * z(Total distance (m per 90 player-min)) - 1.6685 * z(Zone 2 distance (m per 90 player-min)) + 0.2784 * z(Zone 3 distance (m per 90 player-min))

C3 = -0.4675 * z(Rectangular block area: high (m2)) + 0.5477 * z(Rectangular block area: mid (m2)) + 0.6734 * z(Rectangular block area: low (m2))

C4 = 1.0003 * z(Zone 5 distance (m per 90 player-min)) - 0.0005 * z(Top speed (km/h))

C5 = 0.6545 * z(Blocks (count per 90 player-min)) + 0.5539 * z(Clearances (count per 90 player-min))

C6 = 1.0000 * z(Average pressure duration (s))

DPI_raw = 0.4240 * z(C1) + 0.4000 * z(C2) + 0.4041 * z(C3) + 0.4018 * z(C4) + 0.3953 * z(C5) + 0.4355 * z(C6)

DPI_0_10 = 10 * (DPI_raw - (-3.075327)) / 6.301991

