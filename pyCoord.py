# -*- coding: utf-8 -*-
# Standalone helper script (not used by the plugin): converts decimal degrees
# to degrees/minutes and degrees/minutes/seconds.


def dd2dm(_dd):
    _dd = float(_dd)
    d = int(_dd)
    m = abs(_dd - d) * 60.0
    return "{}°{:.6f}'".format(d, m)


def dd2dms(_dd):
    _dd = float(_dd)
    d = int(_dd)
    m = abs(_dd - d) * 60.0
    s = (m - int(m)) * 60
    return "{}°{:d}'{:.0f}''".format(d, int(m), s)


if __name__ == '__main__':
    with open('Coordonnes-sediment-previsionnel.csv') as fin:
        data = fin.readlines()

    with open('Coordonnees.txt', 'w') as fout:
        for l in data:
            londd = float(l.split(";")[0])
            latdd = float(l.split(";")[1])
            fout.write("{:.6f},{:.6f}|{},{}|{},{}\n".format(
                latdd, londd, dd2dm(latdd), dd2dm(londd), dd2dms(latdd), dd2dms(londd)))
