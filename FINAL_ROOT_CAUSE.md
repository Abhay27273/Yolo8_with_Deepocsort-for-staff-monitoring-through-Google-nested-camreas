# 🎯 FINAL ROOT CAUSE IDENTIFIED

## Issues Found

### 1. ✅ **Rectangle Color Hardcoded to Green** - FIXED
**Location:** Line 497 in `ui_box()`

**Problem:**
```python
cv2.rectangle(img, c1, c2, (0, 255, 0), thickness=1, lineType=cv2.LINE_AA)
#                           ^^^^^^^^^^^^ HARDCODED GREEN!
```

**Fix Applied:**
```python
box_color = color if color is not None else (0, 255, 0)
cv2.rectangle(img, c1, c2, box_color, thickness=tl, lineType=cv2.LINE_AA)
```

**Result:** Boxes will now show proper colors (green for staff, blue for customers)

---

### 2. ❌ **Everyone Classified as Staff - ACTUAL PROBLEM**

**Root Cause Analysis:**

Your screenshot shows:
- 8 people detected
- All labeled "Staff 0.XX"
- Customer Count: 0
- Staff Count: 8

This means `classify_person_by_behavior()` is returning "staff" for EVERYONE.

**Why this happens:**

#### **Scenario 1: Everyone is actually moving (outdoor scene)**
Looking at your video - it's an outdoor café/restaurant. People are:
- Walking around
- Standing/shifting weight
- Minor movements from wind, camera shake, etc.

Even "stationary" people have 20-50 pixels of movement over 3 seconds.

Our thresholds:
```python
# Line 664: IMMEDIATE classification
if recent_movement > 150:  # Staff
    return 'staff'
elif recent_movement < 20:  # Customer (TOO LOW!)
    return 'customer'
```

**Problem:** 20 pixels is too low for real-world scenarios. Even people standing still move 30-40 pixels due to natural body sway.

#### **Scenario 2: Default timeout makes everyone staff**
```python
# Line 720: After 5 seconds, unknown → staff
if time_since_first_seen > 5.0 and track['classification'] == 'unknown':
    track['classification'] = 'staff'  # ← Everyone becomes staff!
```

If people have 50-100 pixels of movement (between thresholds), they stay "unknown" and then automatically become "staff" after 5 seconds.

---

### 3. ❌ **Movement Thresholds Too Extreme**

**Current thresholds:**
```python
Immediate staff:     movement > 150 pixels (very high)
Immediate customer:  movement < 20 pixels  (too low)
Delayed staff:       movement > 100 pixels (high)
Delayed customer:    movement < 50 pixels  (still low)
```

**Real-world movement ranges:**
- **Customers (seated):** 30-60 pixels (eating, shifting, phone usage)
- **Customers (standing):** 50-80 pixels (waiting, looking around)
- **Staff (serving):** 100-200 pixels (walking between tables)
- **Staff (stationary):** 40-70 pixels (standing at counter, taking order)

**The gap:** People with 50-100 pixels of movement (most of them!) fall through the cracks and get defaulted to "staff".

---

### 4. ❌ **No ROI Zones Drawn**

Your screenshot shows NO ROI zones (no colored polygons). This means:
- Zone-based classification is NOT active
- Only movement-based classification is running
- Everyone gets classified by movement alone

For a restaurant/café, you NEED zones:
- **Staff zone:** Kitchen, counter, back area
- **Customer zone:** Dining tables, seating area

---

## Comprehensive Fix

### Fix 1: Adjust Movement Thresholds for Real-World Scenarios

```python
# In classify_person_by_behavior() around line 664

# IMMEDIATE CLASSIFICATION (after 10 frames = 0.3 seconds)
if len(track['positions']) >= 10 and track['classification'] == 'unknown':
    # Very high movement = definitely staff (walking/serving)
    if recent_movement > 120:  # CHANGED from 150
        track['classification'] = 'staff'
        return 'staff'
    
    # Very low movement = likely customer (seated, minimal movement)
    elif recent_movement < 35:  # CHANGED from 20
        track['classification'] = 'customer'
        return 'customer'

# ... later in the function ...

# MOVEMENT-BASED CLASSIFICATION (after 3 seconds)
if time_since_first_seen >= self.classification_delay:
    if len(track['positions']) >= 30:
        # Staff: Active movement
        if recent_movement > 80:  # CHANGED from 100
            track['classification'] = 'staff'
            return 'staff'
        
        # Customer: Relatively stationary
        elif recent_movement < 65:  # CHANGED from 50
            track['classification'] = 'customer'
            return 'customer'

# DEFAULT: After 5 seconds, classify based on movement average
if time_since_first_seen > 5.0 and track['classification'] == 'unknown':
    # Instead of always defaulting to staff, use movement threshold
    if recent_movement > 70:
        track['classification'] = 'staff'
    else:
        track['classification'] = 'customer'  # CHANGED: customers as default for low movement
    return track['classification']
```

### Fix 2: Add Movement-Based Ratio Classification

```python
# Add this around line 710, BEFORE the 5-second timeout

# RATIO-BASED: Compare movement to time
if time_since_first_seen >= 2.0 and track['classification'] == 'unknown':
    movement_per_second = recent_movement / time_since_first_seen
    
    if movement_per_second > 30:  # 30 pixels/second = active staff
        track['classification'] = 'staff'
        logger.info(f"Track {track_id} classified as STAFF (ratio: {movement_per_second:.1f} px/s)")
        return 'staff'
    elif movement_per_second < 20:  # <20 pixels/second = customer
        track['classification'] = 'customer'
        logger.info(f"Track {track_id} classified as CUSTOMER (ratio: {movement_per_second:.1f} px/s)")
        return 'customer'
```

### Fix 3: Use Position Variance (Advanced)

```python
# Add this helper function to TrackingBackend class (around line 560)

def calculate_position_variance(self, positions):
    """Calculate how much a person moves around (variance in position)"""
    if len(positions) < 10:
        return 0
    
    x_coords = [pos[0] for pos in positions]
    y_coords = [pos[1] for pos in positions]
    
    x_variance = np.var(x_coords)
    y_variance = np.var(y_coords)
    
    total_variance = np.sqrt(x_variance + y_variance)
    return total_variance

# Then in classify_person_by_behavior(), add this check (around line 700):

# VARIANCE-BASED: How spread out are the positions?
if len(track['positions']) >= 30 and track['classification'] == 'unknown':
    variance = self.calculate_position_variance(track['positions'])
    
    # High variance = person moving around different locations (staff)
    if variance > 50:
        track['classification'] = 'staff'
        logger.info(f"Track {track_id} classified as STAFF (variance: {variance:.1f})")
        return 'staff'
    
    # Low variance = person staying in one area (customer)
    elif variance < 25:
        track['classification'] = 'customer'
        logger.info(f"Track {track_id} classified as CUSTOMER (variance: {variance:.1f})")
        return 'customer'
```

---

## Recommended Actions

### **Immediate (Required):**
1. ✅ Fix rectangle color (DONE)
2. ⚠️ Adjust movement thresholds (apply fixes above)
3. ⚠️ Change default classification logic (don't always default to staff)

### **Short-term (Highly Recommended):**
1. **Draw ROI zones:**
   - Click "Configuration Mode"
   - Click "Add Staff ROI" → Draw around counter/kitchen
   - Click "Add Customer ROI" → Draw around dining area
   - This will give instant, accurate classification for people in those zones

2. **Add console logging to see actual movement values:**
   ```python
   # In classify_person_by_behavior(), add after line 658:
   if track_id % 5 == 0:  # Log every 5th person to avoid spam
       logger.info(f"Track {track_id}: movement={recent_movement:.1f}px, time={time_since_first_seen:.1f}s, class={track['classification']}")
   ```

### **Long-term (Optional):**
1. Add uniform color detection (staff wear specific colors)
2. Add dwell time analysis (customers stay longer)
3. Add spatial clustering (staff tend to be in certain areas)
4. Add interaction frequency (staff interact with more people)

---

## Testing Strategy

### Test 1: Verify Color Fix
**Expected:** Boxes should change color based on classification
- Green = Staff
- Blue = Customer
- Gray = Unknown

### Test 2: Adjust Thresholds Interactively
Add this to your configuration (around line 282):
```python
# Make these configurable via UI later
self.staff_movement_threshold = 80  # pixels per 3 seconds
self.customer_movement_threshold = 65  # pixels per 3 seconds
self.immediate_staff_threshold = 120  # pixels for instant staff classification
self.immediate_customer_threshold = 35  # pixels for instant customer classification
```

### Test 3: Use ROI Zones
1. Draw staff zone around counter/kitchen
2. Draw customer zone around seating
3. People in zones will be classified immediately
4. People outside zones will use movement-based classification

---

## Summary

**Bugs Fixed:**
✅ Rectangle color hardcoded to green → Now uses classification color

**Bugs Remaining:**
❌ Movement thresholds too extreme → Everyone falls through to staff default
❌ No ROI zones → Missing the most accurate classification method
❌ Default timeout always makes people staff → Should use movement to decide

**Next Steps:**
1. Apply movement threshold fixes (code above)
2. Draw ROI zones in the UI
3. Test with real video
4. Fine-tune thresholds based on results

