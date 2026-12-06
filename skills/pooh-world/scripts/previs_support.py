"""Contact decisions shared by the Blender fitter and the interval audit. Z is up."""
import math
from statistics import median


def classify(hip, chest, legs, height):
    """Each leg contains hip socket, knee and ankle in world coordinates."""
    if hip is None or chest is None or not legs:
        return 'standing'
    if abs(chest[2] - hip[2]) < .52 * math.dist(chest, hip):
        return 'lying'
    seated = kneeling = 0
    for socket, knee, ankle in legs:
        a = [x-y for x, y in zip(socket, knee)]
        b = [x-y for x, y in zip(ankle, knee)]
        norm = math.hypot(*a) * math.hypot(*b)
        bent = norm > 0 and sum(x*y for x, y in zip(a, b)) > -.55 * norm
        seated += bent and abs(socket[2] - knee[2]) < .13 * height and knee[2]-ankle[2] > .09*height
        kneeling += bent and knee[2] <= ankle[2]+.08*height and socket[2]-knee[2] > .10*height
    if seated == len(legs):
        return 'sitting'
    return 'kneeling' if kneeling else 'standing'


def mask_state(box, support_y, *, unclear=False):
    """Y down, original normalized image coordinates. Missing ground cannot prove flight."""
    if unclear or box is None or box[3] >= .993 or box[3]-box[1] < .028:
        return 'unknown'
    if support_y is not None and support_y-box[3] > max(.025, .16*(box[3]-box[1])):
        return 'airborne'
    return 'visible'


def contact(mode, gap, height):
    if gap is None or abs(gap) > .5*height:
        return 'support_far'
    # A seated person's floor often lies less than half a standing height below the hips.
    if mode == 'sitting' and gap > .18*height:
        return 'support_far'
    return 'grounded'


def smooth(rows):
    """Three consecutive supported observations within one shot; leave isolated jumps at baseline."""
    for row in rows:
        row['offset'] = -row['gap'] if row['status'] == 'grounded' else 0.
    original = [r['offset'] for r in rows]
    supported = [r['status']=='grounded' for r in rows]
    for i in range(1,len(rows)):
        left,mid = rows[i-1:i+1]
        if not (supported[i-1] and supported[i]) or left['shot']!=mid['shot']:
            continue
        a,b = original[i-1:i+1]
        threshold = .12*mid['height']
        if abs(b-a) > threshold and left['status'] != 'offset_jump':
            mid.update(offset=0., status='offset_jump')
        elif i+1 < len(rows) and supported[i+1] and rows[i+1]['shot']==mid['shot']:
            mid['offset'] = median((a,b,original[i+1]))
    return rows


def replacement(base_now, prior_delta, new_delta):
    """Replace a previously applied local translation on the same sampled carrier."""
    return tuple(x-old+new for x, old, new in zip(base_now, prior_delta, new_delta))

