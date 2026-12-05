from math import floor



def hex_center(grid, column, row):
    """ Return a hex center in coordinates within its map image."""

    #Calculate the position in VASSAL's grid orientation.
    grid_x = grid["x0"] + column * grid["dx"]
    grid_y = grid["y0"] + row * grid["dy"]

    #Alternate columns are shifted by half the spacing. 
    if column % 2 != 0:
        grid_y += grid["dy"] / 2

    #VASSAL swaps the axes for a sidways grid
    if grid["sideways"]:
        return grid_y, grid_x

    return grid_x, grid_y


def projected_hex_distance(grid, start, destination):
    """Count air hexes on the staggered lattice, including gaps in the board artwork."""
    dx, dy = (end - begin for begin, end in zip(start, destination))
    if grid["sideways"]:
        dx, dy = dy, dx
    q = dx / grid["dx"]
    r = dy / grid["dy"] - q / 2
    column, row = round(q), round(r)
    if max(abs(q - column), abs(r - row)) > 0.3:
        return None
    return max(abs(column), abs(row), abs(column + row))

def nearest_hex(grid, image_x, image_y):
    """Find the closest hex center to an image position."""

    #Convert the click into the grid's orientation.
    if grid["sideways"]:
        grid_x, grid_y = image_y, image_x
    else:
        grid_x, grid_y = image_x, image_y

    approximate_column = floor(
        (grid_x - grid["x0"]) / grid["dx"]
    )

    best = None
    best_distance = float("inf")

    #Check nearby centers, including staggered columns.
    for column in range(
        approximate_column - 1 ,
        approximate_column + 3,
    ):
        shift = grid["dy"] / 2 if column % 2 else 0 

        approximate_row = floor(
            (grid_y - grid["y0"] - shift) / grid["dy"]
        )

        for row in range(approximate_row - 1 , approximate_row + 3):
            center_x, center_y = hex_center(grid, column, row)

            distance = (
                (center_x - image_x) ** 2
                + (center_y - image_y) ** 2
            )

            if distance < best_distance:
                best_distance = distance
                best = (column, row, center_x, center_y)

    return best

def printed_hex_number(region, column, row):
    """Convert internal grid indices to the game's hex number"""

    grid = region["grid"]
    numbering = region["numbering"]

    xs = [x for x, y in region["boundary"]]
    ys = [y for x, y in region["boundary"]]

    width = max(xs) - min(xs)
    height = max(ys) - min(ys)

    #Region dimension control descending numbering in VASSAL
    max_rows = floor(height / grid["dx"] + 0.5)
    max_columns = floor(width / grid["dy"] + 0.5)

    horizontal_descends = numbering["hDescend"] == "true"
    vertical_descends = numbering["vDescend"] == "true"

    numbered_column = column
    numbered_row = row 

    if grid["sideways"]:
        if vertical_descends:
            numbered_column = max_rows - column

        if horizontal_descends:
            numbered_row = max_columns - row
    else:
        if horizontal_descends:
            numbered_column = max_columns - column

        if vertical_descends:
            numbered_row = max_rows - row

    #Numbering can shift on alternate grid columns
    if numbering["stagger"] == "true" and column % 2 != 0:
        descends = (
            horizontal_descends
            if grid["sideways"]
            else vertical_descends
        )

        numbered_row += -1 if descends else 1

    horizontal = numbered_column + int(numbering["hOff"])
    vertical = numbered_row + int(numbering["vOff"])

    horizontal_digits = int(numbering["hLeading"]) + 1 
    vertical_digits = int(numbering["vLeading"]) + 1

    horizontal_text = f"{horizontal:0{horizontal_digits}d}"
    vertical_text = f"{vertical:0{vertical_digits}d}"

    separator = numbering["sep"]

    if numbering["first"] == "H": 
        return horizontal_text + separator + vertical_text

    return vertical_text + separator + horizontal_text

def hex_vertices(grid, center_x, center_y):
    """Return six vertices, ordered to match our side numbers."""

    dx = grid["dx"]
    dy = grid["dy"]

    if grid["sideways"]:
        offsets = [
            (0, -2 * dx / 3),
            (dy / 2 , -dx / 3 ),
            (dy / 2 , dx / 3 ),
            (0, 2 * dx / 3),
            (-dy / 2, dx / 3),
            (-dy / 2 , -dx / 3)
        ]
    else: 
        offsets = [
            (-dx / 3, -dy / 2),
            (dx / 3, -dy / 2),
            (2 * dx / 3, 0),
            (dx / 3, dy / 2),
            (-dx / 3, dy / 2),
            (-2 * dx / 3, 0),
        ]

    return [
        (center_x + x , center_y + y)
        for x,y in offsets
    ]

def nearest_hexside(grid, center_x, center_y, click_x, click_y):
    """Return the nearest side and its two endpoints."""

    vertices = hex_vertices(grid, center_x, center_y)
    best = None
    best_distance = float("inf")

    for side in range(6):
        start = vertices[side]
        end = vertices[(side + 1 ) % 6]

        vx = end[0] - start[0]
        vy = end[1] - start[1]

        fraction = (
            (click_x - start[0]) * vx 
            + (click_y - start[1]) * vy
        ) / (vx * vx + vy * vy)

        fraction = max(0, min(1, fraction))

        closest_x = start[0] + fraction * vx
        closest_y = start[1] + fraction * vy

        distance = (
            (click_x - closest_x) ** 2 
            + (click_y - closest_y ) ** 2 
        )

        if distance < best_distance:
            best_distance = distance 
            best = (side, start, end)

    return best

#limits use our internal column and row values.
#Each board/region can have different limits for even and odd columns.
#Any limit that is omitted remains unrestricted
playable_limits = {
    ("Map 3", "FB-SH") : {
        "even" : {"max_row" : 72},
        "odd" : {"max_row" : 71}
    },
    ("Map 6", "FB-SH"): {
        "even" : {"max_row" : 72}, 
        "odd" : {"max_row" : 71}, 
    },
}

playable_exclusions = {
    ("Map 8", "BK-SH"): {
        "columns" : {6},
    },
    ("Map 8", "BK-TH"): {
        "columns" : {6},
    },
    ("Map 8", "HP-C"): {
        "rows" : {6},
    },
    ("Map 2", "BK-TJ"): {
     "columns" : {44}
    },
    ("Map 5", "BK-SI"): {
     "columns" : {6}
    },
    ("Map 5", "BK-TJ"): {
        "hexes" : {(6,6)}
    },
    ("Map 8", "HP-C"): {
        "columns" : {6}
    },
    ("Map 2", "FB-QH"): {
        "columns" : {46}
    },
    ("Map 3", "FB-RH") :{
        "columns" : {46}
    },
    ("Map 3", "FB-SH") :{
        "columns" : {46}
    },
    ("Map 3", "FB-QH") :{
        "columns" : {46}
    }
}

# Northern board, southern board, printed region, their two edge columns,
# the northern row range, and the shift to the matching southern row.
CAMPAIGN_SEAM_ROWS = (
    ("Map 2", "Map 5", "BK-TJ", 76, 0, range(6, 29), 0),
    ("Map 2", "Map 5", "BK-UJ", 76, 0, range(28, 38), 0),
    ("Map 2", "Map 5", "HP-A", 76, 0, range(37, 52), 0),
    ("Map 2", "Map 5", "FB-PH", 76, 1, range(51, 82), -1),
    ("Map 2", "Map 5", "FB-QH", 76, 0, range(81, 101), 0),
    ("Map 3", "Map 6", "FB-QH", 76, 1, range(0, 12), 0),
    ("Map 3", "Map 6", "FB-RH", 76, 0, range(13, 43), 0),
    ("Map 3", "Map 6", "FB-SH", 76, 0, range(42, 73), 0),
    ("Map 5", "Map 8", "BK-SH", 71, 0, range(0, 8), 0),
    ("Map 5", "Map 8", "BK-TH", 71, 0, range(7, 24), 0),
    ("Map 5", "Map 8", "HP-C", 71, 0, range(23, 36), 0),
    ("Map 5", "Map 8", "FB-OG", 71, 0, range(35, 51), 1),
    ("Map 5", "Map 8", "FB-PG", 72, 0, range(51, 82), 1),
    ("Map 5", "Map 8", "FB-QG", 72, 0, range(81, 100), 1),
    ("Map 6", "Map 9", "FB-QG", 72, 0, range(0, 13), 0),
    ("Map 6", "Map 9", "FB-RG", 71, 0, range(12, 43), 0),
    ("Map 6", "Map 9", "FB-SG", 71, 0, range(42, 73), 0),
    ("Map 8", "Map 11", "FB-PE", 54, 0, (81,), 0),
    ("Map 9", "Map 12", "FB-QE", 54, 0, (12,), 0),
    ("Map 9", "Map 12", "FB-RE", 54, 0, (42,), 0),
)

# Western board, eastern board, printed region, their two edge rows,
# the western columns, and the shift to the matching eastern column.
CAMPAIGN_SEAM_COLUMNS = (
    ("Map 2", "Map 3", "FB-QH", 100, 0, range(48, 78, 2), 0),
    ("Map 5", "Map 6", "FB-QG", 99, 0, (*range(23, 73, 2), 72), 0),
    ("Map 5", "Map 6", "FB-QH", 100, 0, range(0, 24, 2), 1),
    ("Map 8", "Map 9", "FB-QE", 100, 0, (52, 54), -1),
    ("Map 8", "Map 9", "FB-QF", 100, 1, range(2, 54, 2), 0),
    ("Map 8", "Map 9", "FB-QG", 100, 0, (1,), 0),
    ("Map 11", "Map 12", "FB-QE", 99, 0, range(1, 25, 2), 0),
    ("Map 11", "Map 12", "MN-QD", 99, 0, range(45, 51, 2), 0),
    ("Map 11", "Map 12", "MN-QE", 99, 0, range(23, 47, 2), 0),
)


def _campaign_seam_aliases():
    aliases = {}
    for north, south, region, north_column, south_column, rows, shift in CAMPAIGN_SEAM_ROWS:
        for row in rows:
            southern_key = (south, region, south_column, row + shift)
            aliases[(north, region, north_column, row)] = southern_key
            aliases.setdefault(southern_key, southern_key)
    for west, east, region, west_row, east_row, columns, shift in CAMPAIGN_SEAM_COLUMNS:
        for column in columns:
            eastern_key = (east, region, column + shift, east_row)
            aliases[(west, region, column, west_row)] = eastern_key
            aliases.setdefault(eastern_key, eastern_key)
    # The OG overlay also labels the printed PG:0000 cell as OG:1600.
    aliases[("Map 5", "FB-OG", 71, 51)] = ("Map 8", "FB-PG", 0, 52)
    aliases[("Map 8", "FB-OG", 0, 52)] = ("Map 8", "FB-PG", 0, 52)
    # QG:1800 lies mostly on the western boards at the four-board corner.
    aliases[("Map 9", "FB-QG", 0, 0)] = ("Map 8", "FB-QG", 0, 100)
    # The Map 3 QH/RH boundary previously ran through the RH:00 and RH:01
    # columns. Preserve saves addressed through that older QH overlay.
    for column in range(47, 77):
        rows = (11, 12) if column % 2 else (12,)
        for row in rows:
            corrected = ("Map 3", "FB-RH", column, row + 1)
            aliases[("Map 3", "FB-QH", column, row)] = corrected
            aliases.setdefault(corrected, corrected)
        if column % 2 == 0:
            # The straight region boundary intersects the side of QH:29.
            western = ("Map 3", "FB-QH", column, 11)
            aliases[("Map 3", "FB-RH", column, 12)] = western
            aliases.setdefault(western, western)
    for source, target in aliases.items():
        # A cell at a four-board corner can be listed in both seam directions.
        while aliases[target] != target:
            target = aliases[target]
        aliases[source] = target
    return aliases


_CAMPAIGN_SEAM_ALIASES = _campaign_seam_aliases()


def shared_campaign_seam_key(key):
    """Use one established key for all fragments of a reviewed seam hex."""
    return _CAMPAIGN_SEAM_ALIASES.get(key)


def is_playable_hex(board_id, region_name, column, row):
    """Check the calibrated playable limits for this grid."""

    # The narrow F polygons on Map 6 overlay the printed G:xx00 cells.
    # The first printed F row is on Map 9.
    if board_id == "Map 6" and region_name in ("FB-QF", "FB-RF", "FB-SF"):
        return False

    if (
        board_id == "Map 12"
        and region_name == "MN-SD"
        and row == 73
        and column % 2 == 0 
    ): 
        return False

    if (
        board_id == "Map 2"
        and region_name == "HP-ZF"
        and row == 84
        and column % 2 != 0 
    ):
        return False

    if (
        board_id == "Map 12"
        and region_name == "FB-SE"
        and row == 73 
        and column % 2 == 0 
    ): 
        return False 

    if (
        board_id == "Map 11"
        and region_name == "MN-OE"
        and row < 34
    ):
        return False

    if (
        board_id == "Map 11"
        and region_name == "MN-OE"
        and row == 34
        and column % 2 == 0
    ):
        return False 

    if (
        board_id == "Map 8"
        and region_name == "FB-OF"
        and row == 34 
        and column % 2 == 0 
    ):
        return False

    if (
        board_id == "Map 11" 
        and region_name == "MN-OD"
        and row < 34
    ):
        return False

    if (
        board_id == "Map 11" 
        and region_name == "MN-OD" 
        and row == 34
        and column % 2 == 0
    ):
        return False 
    
    if (
        board_id == "Map 6"
        and region_name == "FB-SG"
        and row == 73 
        and column % 2 == 1
    ):
        return False

    
    exclusions = playable_exclusions.get(
        (board_id, region_name), {}
    )

    if (column, row) in exclusions.get("hexes", set()): 
        return False

    if column in exclusions.get("columns", set()):
        return False

    if row in exclusions.get("rows", set()):
        return False 
    
    region_limits = playable_limits.get(
        (board_id, region_name), {}
    ) 

    parity = "odd" if column % 2 else "even"

    limits = region_limits.get(parity, {})

    if "min_column" in limits and column < limits["min_column"]:
        return False

    if "max_column" in limits and column > limits["max_column"]:
        return False

    if "min_row" in limits and row < limits["min_row"]:
        return False

    if "max_row" in limits and row > limits["max_row"]:
        return False

    return True

if __name__ == "__main__":
    from maps.campaign_grid_definitions import barbarossa_grids

    region = barbarossa_grids["Map 2"]["regions"][0]

    center = hex_center(region["grid"], 8, 45)
    number = printed_hex_number(region, 8, 45)

    print(f"Region: {region['name']}")
    print(f"Center: {center}")
    print(f"Printed Hex: {number}")
