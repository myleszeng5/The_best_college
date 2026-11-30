def quicksort(liste):
    if len(liste) <=1:
        return liste

    pivot = liste.pop()

    petit =[]
    grand =[]

    for nombre in liste:
        if nombre < pivot:
            petit.append(nombre)
        else:
            grand.append(nombre)

    return quicksort(petit)+[pivot]+quicksort(grand)

l=[1,54,88,0,364,856,1600,5699,96,80,50,47,95,44,68886,9488,3,5,4,3,2,9,78,64,969,475,355,24,65,878,]

print(quicksort (l))