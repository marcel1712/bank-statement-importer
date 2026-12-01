import pymupdf
import re

#create text with \n and <page_number>
doc = pymupdf.open("./pdf/exstatement.pdf")

#create a new file to write
# with open("./pdf/statement.txt", "wb") as out:


#pass page number to text
    # for i, page in enumerate(doc):
    #     #transform pdf page to only text content
    #     #without the <page_number> and /n
    #     text = page.get_text().encode("utf8")
    #     # print(text)

    #     #write text to file
    #     out.write(text)

#show first and last page
# print(doc[0])
# print(doc[0].get_text())
# print(doc[len(doc) - 1])
# print(doc[len(doc) - 1].get_text())

#creating blocks with pymupdf

# page = doc[0]
# shrinks the visible area to a rectangle x0, y0, x1, y1
#x0 = 101
#y0 = 100
#x1 = 200
#y1 = 200


# set_cropbox returns nothing (None), crop is just None
# the change happens inside the page, it makes the page smaller
# #and only showing the area defined by the rectangle
# crop = page.set_cropbox(pymupdf.Rect(101, 100, 200, 200))

# #clip=None means no clip, so get_text reads the whole page
# #that is now smaller than the original, so we only get the cropped area
# #(this is why we see broken words like "ncamentos")
# croptext = page.get_text("text", clip=crop)
# print("crop: ", croptext)

# #return just the text of the cropped area
# print("crop: ", croptext)

#other way to get a region
#the page is not changed, the rectangle goes in clip

# zone = pymupdf.Rect(101, 100, 200, 200)
# zone_text = page.get_text("text", clip=zone)
# print("zone: ", zone_text)

#important part for this project
# BLOCKS
#looking at get_text function we can change
#the way we extract text

bank_name   = pymupdf.Rect(160, 25, 400, 60)

# TEXT
# "text" is the default, get_text() is the same as get_text("text")
# text = page.get_text("text", clip=bank_name)
# print(text)

# BLOCKS
# block = page.get_text("blocks", clip=bank_name)
# print(block)

#return
#[(165.0, 20.8799991607666, 320.5999755859375, 42.9119987487793, 'Banco Exemplo S.A.\n', 0, 0), (165.0, 43.25, 281.7199401855469, 56.9900016784668, 'Extrato de Conta Corrente\n', 1, 0)]
# the positions are in the format (x0, y0, x1, y1,
#text, block_no, block_type)
# block_type 0 is text and 1 is an image

# words
# words = page.get_text("words", clip=bank_name)
# print(words)

#return the words, one tuple for each word
#[(165.0, 20.87, 213.89, 42.91, 'Banco', 0, 0, 0), (218.34, 20.87, 285.03, 42.91, 'Exemplo', 0, 0, 1), (289.47, 20.87, 320.59, 42.91, 'S.A.', 0, 0, 2), (165.0, 43.25, 196.67, 56.99, 'Extrato', 1, 0, 0), ...]
# the positions are in the format (x0, y0, x1, y1,
#word, block_no, line_no, word_no)

# dict
# dict = page.get_text("dict", clip=bank_name)
# print(dict)

# returns a tree, blocks > lines > spans
# each span has the text, bbox, font name, size and color
# image blocks (type 1) show up here too and they have no lines
# the fonts and sizes are the important part for us

# using with we dont need to close the file
# out.close()

#topic 1

#metadata is doc attribute
#the type of metadata is a dictionary
# print(type(doc.metadata))

# doc.metadata is already a dictionary, so we dont need to copy every key
# metadataDic = {
#     "producer": doc.metadata.get("producer", ""),
#     "format": doc.metadata.get("format", ""),
#     "encryption": doc.metadata.get("encryption", ""),
#     "author": doc.metadata.get("author", ""),
#     "modDate": doc.metadata.get("modDate", ""),
#     "keywords": doc.metadata.get("keywords", ""),
#     "title": doc.metadata.get("title", ""),
#     "creationDate": doc.metadata.get("creationDate", ""),
#     "creator": doc.metadata.get("creator", ""),
#     "subject": doc.metadata.get("subject", ""),
# }

# print(metadataDic)

# the "or {}" is for when the pdf has no metadata (it can be None)
# metadataDic = doc.metadata or {}
# print(metadataDic)

# for page in doc:
#     textblock = page.get_text("blocks")
#     print(textblock)

#second topic getting header and footers

blocksDictionary = {}

def checkin_other_pages(blocks: list, page_number: int):
    # blocks is a list of tuples, so we go through all of them
    for block in blocks:
        x0, y0, x1, y1 = block[:4]

        # round because the floats can change in the last decimals
        key = (round(x0), round(y0), round(x1), round(y1))

        # a set keeps each page only once, so calling the same page twice
        # does not count it twice
        if key not in blocksDictionary:
            blocksDictionary[key] = set()
        blocksDictionary[key].add(page_number)

def get_repeated_blocks():
    # repeated means it showed up in every page of the document
    return {k: v for k, v in blocksDictionary.items() if len(v) == doc.page_count}

def extract_page(page_number: int):
    page = doc[page_number]

    pageHeight = page.rect.height

    # header is the top 15% and footer is the bottom 10%
    headerLimit = pageHeight * 0.15
    footerLimit = pageHeight * 0.90

    headerBlocks = []
    bodyBlocks = []
    footerBlocks = []

    # read the blocks only once, no clip, so no block is cut or duplicated
    for block in page.get_text("blocks"):
        y0 = block[1]
        y1 = block[3]

        if y1 <= headerLimit:
            # the block ends before the header limit
            headerBlocks.append(block)
        elif y0 >= footerLimit:
            # the block starts after the footer limit
            footerBlocks.append(block)
        else:
            # everything else, including blocks that cross a limit
            bodyBlocks.append(block)

    for blocks in [headerBlocks, bodyBlocks, footerBlocks]:
        checkin_other_pages(blocks, page_number)

    return {
        "header": headerBlocks,
        "body": bodyBlocks,
        "footer": footerBlocks,
    }


# for page_number in range(doc.page_count):
#     zones = extract_page(page_number)
#     print("page: ", page_number)
#     print("header: ", [b[4].strip() for b in zones["header"]])
#     print("footer: ", [b[4].strip() for b in zones["footer"]])

# print("repeated blocks: ")
# for position, pages in get_repeated_blocks().items():
#     print(position, pages)

# itauElement = extract_page(1).get("body")
# print(itauElement[6])

#extract_document

# for page in doc:
#     pageHeight = page.rect.height

#     headerHeight = pageHeight - (pageHeight * 0.85)
#     footerHeight = pageHeight - (pageHeight * 0.9)

#     headerzone = pymupdf.Rect(0, 0, page.rect.width, headerHeight)
#     footerzone = pymupdf.Rect(0, footerHeight, page.rect.width, pageHeight)

#     headerText = page.get_text("text", clip=headerzone)
#     footerText = page.get_text("text", clip=footerzone)

#     print("page: ", page.number)
#     print("header content: ", headerText)
#     print("footer content: ", footerText)

def findingAgency_andAccountNumber():

    agencyNumber = None
    accountNumber = None


    for page in doc:
        pageHeight = page.rect.height

        headerHeight = pageHeight - (pageHeight * 0.83)
        footerHeight = pageHeight - (pageHeight * 0.9)

        headerzone = pymupdf.Rect(0, 0, page.rect.width, headerHeight)
        footerzone = pymupdf.Rect(0, footerHeight, page.rect.width, pageHeight)

        headerText = page.get_text("text", clip=headerzone)
        footerText = page.get_text("text", clip=footerzone)

        if agencyNumber is None:
            agencyNumber = re.search(r"Agencia:\s*(\d+)", headerText)
        if accountNumber is None:
            accountNumber = re.search(r"Conta:\s*(\d+(?:-\d)?)", headerText)

        if agencyNumber is None:
            agencyNumber = re.search(r"Agencia:\s*(\d+)", footerText)
        if accountNumber is None:
            accountNumber = re.search(r"Conta:\s*(\d+(?:-\d)?)", footerText)


    data = {
        "agency": agencyNumber.group(1) if agencyNumber else None,
        "account": accountNumber.group(1) if accountNumber else None
    }

    return data

print(findingAgency_andAccountNumber())
