"""Content for the 'More' menu info pages. Plain Python so it is easy to edit.
A block's text is either a paragraph (str) or a bullet list (list). [text](/path/) links are allowed."""

INFO = {
    "anti-tarnish": {
        "title": "Anti-Tarnish Jewellery Explained",
        "heading": "Anti-Tarnish Explained",
        "description": "What anti-tarnish and demi-fine jewellery means, how it differs from ordinary fashion jewellery and how to keep it shining.",
        "intro": "Pieces that keep their shine, wear after wear. Here is what anti-tarnish and demi-fine jewellery means at Sugana Jewels.",
        "blocks": [
            ("What is tarnish?", "Tarnish is the dull, darker layer that forms when a metal reacts with air, moisture, sweat, perfume and cosmetics. It is the reason ordinary fashion jewellery loses its shine so quickly."),
            ("What is anti-tarnish jewellery?", "Anti-tarnish jewellery is finished to resist that reaction, so that it keeps its colour and shine for much longer with regular wear. It is resistant, not immune: how you wear and store a piece still matters."),
            ("What is demi-fine jewellery?", "Demi-fine sits between costume and fine jewellery. It uses better materials and finishing than basic fashion pieces, with a premium look at a friendly price."),
            ("Why choose it?", ["Stays bright for much longer than basic costume jewellery", "Premium look without the price of fine gold or silver", "Designed for daily wear, work and events", "Easy to care for with a few simple habits"]),
            ("Keep it shining", "Wear it last (after perfume and makeup), keep it away from water, wipe it with a soft cloth and store each piece in its pouch. Read the full [care guide](/jewellery-care/)."),
        ],
        "faq": [
            ("Will anti-tarnish jewellery ever fade?", "With very heavy use, water, sweat and chemicals any jewellery can slowly change. Following our care tips keeps it looking good for much longer."),
            ("Is it safe for sensitive skin?", "Skin reacts differently from person to person. If you have known metal allergies, please contact us before ordering."),
        ],
        "cta": ("Shop anti-tarnish jewellery", "/shop/"),
    },
    "size-guide": {
        "title": "Ring, Bracelet & Necklace Size Guide",
        "heading": "Size Guide",
        "description": "Measure your ring, bracelet and necklace size at home with a strip of paper and a ruler. Simple steps for a perfect fit.",
        "intro": "Not sure about your size? Measure at home in two minutes using only a strip of paper and a ruler.",
        "blocks": [
            ("Ring size", ["Cut a thin strip of paper and wrap it around the base of the finger", "Mark where the ends meet and lay the strip flat on a ruler", "Note the length in millimetres: this is your finger circumference", "Or measure the inner diameter of a ring that already fits you"]),
            ("Bracelet size", ["Wrap a strip of paper around your wrist, just below the wrist bone", "Mark where the ends meet and measure the length in millimetres", "Add about 1.5 to 2 cm for a comfortable fit"]),
            ("Necklace length", ["Choker: sits at the base of the neck", "Princess: sits at the collarbone", "Matinee: sits between the collarbone and the bust", "Check the length listed on the product page"]),
            ("Tips", ["Measure at the end of the day when fingers are largest", "If you are between sizes, choose the larger one", "Repeat the measurement and use the average"]),
            ("Need help?", "Send us your measurement on [contact](/contact/) or WhatsApp and we will help you choose the right size. More detail in our blog: [How to find your ring size at home](/blog/how-to-find-your-ring-size-at-home/)."),
        ],
        "faq": [],
        "cta": ("Browse rings", "/shop/category/rings/"),
    },
}
