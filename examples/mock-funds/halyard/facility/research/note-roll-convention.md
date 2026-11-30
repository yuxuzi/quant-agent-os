# Roll convention for continuous series (internal, fictional)

The calendar roll switches a root to its next contract five weekdays before the front expiry. A
continuous series is back-adjusted multiplicatively on the weekday before each roll, so its daily
return on the roll date is the new contract's return. The fund does not roll on volume. Roll
dates and contract codes are kept in the contracts table, so a reader can see every switch.
