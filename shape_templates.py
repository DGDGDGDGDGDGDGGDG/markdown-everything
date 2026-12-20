"""Shapes of digits in common free fonts, written by make_shape_templates.py (do not edit by hand)."""

ROWS, COLUMNS = 20, 14

# (character, aspect ratio of the ink, grid as hex)
DIGITS = [
    ('0', 0.659, '03803f81ef0e0e701dc07701dc03e00f803e00f803e00dc03701dc07701ce0e1ef03f8'),  # dejavu-sans
    ('1', 0.598, '0783fe0ff800e003800e003800e003800e003800e003800e003800e003800e07ffdfff'),  # dejavu-sans
    ('2', 0.618, '0780ffcfffb80f801c007001c007001c00e007803c01e00f007003801c00e00fffffff'),  # dejavu-sans
    ('3', 0.637, '0781ffc78f900f001c007001c00f00f03f80ff800f001c007000c007001e00ff9fbff8'),  # dejavu-sans
    ('4', 0.736, '00f003c01f00fc037019c067031c1c7061c3070c1c607381cfffffff007001c007001c'),  # dejavu-sans
    ('5', 0.640, '7ff9ffe7ff9c007001c007001ff07ff101e003c007001c003000c007001f00ffffbff8'),  # dejavu-sans
    ('6', 0.670, '01c01fe1f387023801c0070018f06ff3f1ef81fc07700dc03700dc03301ce0f1e783fc'),  # dejavu-sans
    ('7', 0.644, 'ffffffffffc00f003800e007001c00f003800e007001c00e003801e007001c00e00380'),  # dejavu-sans
    ('8', 0.659, '03807fc3ef9e07701dc07701dc073c783f81ff1e0f701dc03e00f803701dc073e787fc'),  # dejavu-sans
    ('9', 0.670, '03807f83cf0e0e701d807601d807601dc07703cf1f1fec1e3001c007003881c39f0ff0'),  # dejavu-sans
    ('0', 0.791, '03803f81ff0ffe7c7de1f783de0ff83fe0ff83fe0ff83de0f783de1f7c7cffe1ff03f8'),  # dejavu-sans-bold
    ('1', 0.713, '07c3ff0ffc3ff0f7c01f007c01f007c01f007c01f007c01f007c01f007c1fff7ffdfff'),  # dejavu-sans-bold
    ('2', 0.719, '0781ffc7ff9fff70fc01f007c01f007c03e01f80fc07e03f01f80f807c03ffffffffff'),  # dejavu-sans-bold
    ('3', 0.725, '0781ffc7ff9fff407c01f007c01f0ff83f80ff83ff007c00f003c01fc07fffffffbffc'),  # dejavu-sans-bold
    ('4', 0.839, '01f007c03f01fc07f01fc0ef073c1cf0e3c38f1c3cf0f3fffffffffffffc03c00f003c'),  # dejavu-sans-bold
    ('5', 0.742, '7ff9ffe7ff9ffe7801e007801ff87ff9ffe70fc01f003c00f003e01fe0ffffefff9ff8'),  # dejavu-sans-bold
    ('6', 0.769, '01c01fe1ff8ffe3e01f007801e007ff1ffefffff1f7c3de0f783df0f7c7cffe1ff83fc'),  # dejavu-sans-bold
    ('7', 0.759, 'ffffffffffffff007c01f007803e00f007c01f00f803e00f007c01e00f803e01f007c0'),  # dejavu-sans-bold
    ('8', 0.758, '03807fc3ff9fff7c7de0f783df1f3ff87fc1ff0fbf783de0ff83de0f7c7dfff3ff87fc'),  # dejavu-sans-bold
    ('9', 0.769, '03807f83ff1ffe7879e1ff83fe0f787de1f7ffcfff1ffc1cf003c01e00f8ffc3ff0ff0'),  # dejavu-sans-bold
    ('0', 0.671, '03807f83ff8e0e701dc07600f803e00f803e00f803e00f803600dc07701ce0e1ff03f8'),  # liberation-sans
    ('1', 0.627, '03801e01f81ee073810e003800e003800e003800e003800e003800e003800e0fffffff'),  # liberation-sans
    ('2', 0.655, '03807fc3ff9e0f701dc07001c007003800e00f007803801c00e007003801c00fffffff'),  # liberation-sans
    ('3', 0.671, '03807fc3ff9c0e701d807001c00700781fc07e003e001c003000f803701dc073ff87fc'),  # liberation-sans
    ('4', 0.723, '007003c00f007c01b00cc073018c0c3070c1830c0c703180cfffffff003000c003000c'),  # liberation-sans
    ('5', 0.679, '3ff8ffe7ff9c007001c007001c007ff1ffe703c007000c003000c803601dc0f3ff87fc'),  # liberation-sans
    ('6', 0.659, '03803fc1ff8e0e7019c006001800eff3fbef03bc07e01d803600dc07701ce0e1ff83fc'),  # liberation-sans
    ('7', 0.663, 'ffffffffffc007003800c007001800e007001c006003800c007001c007001800600380'),  # liberation-sans
    ('8', 0.671, '03807fc3c79c07701dc07701dc073c787f81ff0e0e701d803e00f803701dc073c787fc'),  # liberation-sans
    ('9', 0.647, '03807f83ff1e0e701f807e01f807e01dc07703cf1f1fcc1c3001c0077039c0e3ff07f8'),  # liberation-sans
    ('0', 0.671, '03807f83ff8ffe783de0f783fe0ff03fc0ff03fc0ff83fe0f783de0f787cffe3ff03f8'),  # liberation-sans-bold
    ('1', 0.675, '03c03f03fc1ff07bc18f003c00f003c00f003c00f003c00f003c00f003c00f0fffffff'),  # liberation-sans-bold
    ('2', 0.690, '03807fc3ff9fff7c3de0f003c00f007c03e01f00f807c03e01f00f807c01ffffffffff'),  # liberation-sans-bold
    ('3', 0.694, '03807fc3ff9fff783de0f003c00f00f81fc07e01fe003c00f003fe0f783dfff3ff87fc'),  # liberation-sans-bold
    ('4', 0.771, '00f007c01f00fc03f01dc067039c1c7071c3870e1c7073c1cfffffff007001c007001c'),  # liberation-sans-bold
    ('5', 0.702, '3ffcfff7ffde007801e007801ef87ff1ffe7c7de0f003c00f003fe0f783dfff3ff87fc'),  # liberation-sans-bold
    ('6', 0.682, '01c03fc1ff8fff3c3de007801e007bf3ffefffff0f783de07781de0f7c3cfff1ff83fc'),  # liberation-sans-bold
    ('7', 0.687, 'ffffffffffffff003c01e007803c01e007803c00f007801e00f803c00f003c00f007c0'),  # liberation-sans-bold
    ('8', 0.694, '03807fc3ff9f1f783de0f783de0f3ef87fc1ff0ffe783fe0ff83fe0f783df1f3ff87fc'),  # liberation-sans-bold
    ('9', 0.682, '03807f83ff9ffe787de0ff83fe0f783de0f7efcfff1f9c00f003c20f787dffe3ff07f8'),  # liberation-sans-bold
    ('0', 0.642, '03803f81830e0e3019c07701dc07701d803e00d803701dc07701dc073018e0e18303f8'),  # liberation-serif
    ('1', 0.544, '00800e00f81ee003800e003800e003800e003800e003800e003800e003800e00380fff'),  # liberation-serif
    ('2', 0.608, '0f81ffc603980f601c007001c007003c00e003001800c006007003001801c00fffffff'),  # liberation-serif
    ('3', 0.605, '0f01ffc607900e403c00f003800e00703f00fe000e001c007001c007c01f007c03bffc'),  # liberation-serif
    ('4', 0.709, '003001c007003c01f005c027019c0c7021c1870c1c207181cfffffff007001c007001c'),  # liberation-serif
    ('5', 0.600, '7ff9ffe7ff9800600180060018006001ffc0038007001c007001c007c01f007e03bff8'),  # liberation-serif
    ('6', 0.630, '01e01fe1c08e023801c007001c007003ffcf83bc07f01dc07700dc07301ce0718183fc'),  # liberation-serif
    ('7', 0.620, 'fffffffffff002c01800c0030018006003000c006003000c007001800c003001800600'),  # liberation-serif
    ('8', 0.630, '07807fc3839c0e701dc07701dc0e38387f81ff0c0e701fc07e01f807f01dc077038ffc'),  # liberation-serif
    ('9', 0.630, '03807f83839c0e701fc07f01fc07701dc07383c7ff001c007001c007003980e6071ff8'),  # liberation-serif
    ('0', 0.696, '03803f81ff0e0e3019c07701d803e00f803e00f803e00d803701dc073018e0e1ff03f8'),  # carlito
    ('1', 0.584, '01c00f007c07f03dc3e7061c007001c007001c007001c007001c007001c00703ffcfff'),  # carlito
    ('2', 0.654, '03803f81ff8e0e701dc07001c007001800e007003801e00f007003801e00e007ffffff'),  # carlito
    ('3', 0.633, '03803fc1ff8e0f701dc07001c00700380fc03f001e001c003000f803701de0f3ff83f8'),  # carlito
    ('4', 0.740, '007001c00f007c01b00cc073018c0c3070c3830c0c6033fff7ffc00c003000c003000c'),  # carlito
    ('5', 0.615, '1ffc7ff1ff86001800e003800c003ff0ffe003c007001c003000c007001d80efff0ff8'),  # carlito
    ('6', 0.634, '007003801c00f003801c00e007801dc0ffc7c79c07701f803e00d803701ce0e3cf87fc'),  # carlito
    ('7', 0.662, 'ffffffffffc007001800e003001c00e003801c007003800e007001c00e003801c00700'),  # carlito
    ('8', 0.607, '03803f83ef8e0e701dc07701dc0638387fc1ff0e1e701fc07f01fc07701dc0f3ef87fc'),  # carlito
    ('9', 0.628, '03803f83ff9e0f701f803e00f803f01dc0f3ff8ffe077003c00e007003801c00f00780'),  # carlito
]
