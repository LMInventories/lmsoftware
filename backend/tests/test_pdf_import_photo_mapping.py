"""Photo -> room mapping for PDFs whose headings are numbered across ALL sections
("8. ENTRANCE & HALLWAY"), so "Ref #8.1" means section 8, not the 8th room."""
from routes import pdf_import as pi

ROOMS = [{'name': 'Entrance & Hallway'}, {'name': 'Bathroom'}]


def _e(page, y, x, ref):
    return {'url': f'u{page}-{y}-{x}', 'ref': ref, 'page': page, 'y': y, 'x': x}


def test_section_numbers_not_room_index_decide_the_room():
    pt = {0: 'hdr\n5.HEALTH & SAFETY\nx', 1: 'hdr\n8.ENTRANCE & HALLWAY\nx',
          2: 'hdr\n8.ENTRANCE & HALLWAY (CONT.)\nx', 3: 'hdr\n9.BATHROOM\nx'}
    heads = pi._page_section_headings(pt)
    smap = pi._section_room_map(heads, ROOMS)
    assert smap == {8: 'Entrance & Hallway', 9: 'Bathroom'}
    images = {
        0: [_e(0, 80, 16, '5.1')],                          # Health & Safety: no room
        1: [_e(1, 80, 16, '8'), _e(1, 80, 153, '8.1')],
        2: [_e(2, 80, 16, None)],                          # no ref, but on a "(CONT.)" page
        3: [_e(3, 80, 16, '9'), _e(3, 80, 153, '9.2')],
    }
    rp, un = pi._map_images_to_rooms(pt, images, ROOMS, room_index_map={1: 'Entrance & Hallway', 2: 'Bathroom'},
                                     section_room_map=smap, page_headings=heads)
    assert [e['url'] for e in rp['Entrance & Hallway']] == ['u1-80-16', 'u1-80-153', 'u2-80-16']
    assert [e['url'] for e in rp['Bathroom']] == ['u3-80-16', 'u3-80-153']
    assert [e['url'] for e in un] == ['u0-80-16']


def test_unnumbered_pdfs_still_use_room_index():
    images = {0: [_e(0, 10, 0, '2.1')]}
    rp, _ = pi._map_images_to_rooms({0: 'x'}, images, ROOMS, room_index_map={1: 'Entrance & Hallway', 2: 'Bathroom'})
    assert list(rp) == ['Bathroom']


def test_heading_text_strips_number_and_continuation():
    assert pi._heading_text('8. ENTRANCE & HALLWAY (CONT.)') == 'ENTRANCE & HALLWAY'
    assert pi._heading_text('8.5 Walls') == '8.5 Walls'
