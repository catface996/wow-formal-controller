"""Module 1, data collection: every poll_s seconds one shared record (data/snapshot.json) of the five characters
(position, hp, power, attacked and by whom) and of every hostile or neutral mob any of them sees within range_yd.

Readers: collector.snapshot.read() and collector.snapshot.is_stale()."""
